"""SQLite persistence for ANIFLIX.

The Telegram archive channel remains the file store and legacy state recovery source.
SQLite stores a versioned state snapshot plus verified archive metadata. Existing
archive messages and deep-link IDs are never modified by this module.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)
SCHEMA_VERSION = 3


class SQLiteStore:
    def __init__(self, path: str = "data/aniflix.sqlite3"):
        self.path = str(path or "data/aniflix.sqlite3")
        Path(self.path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = self._connect()
        try:
            self._migrate()
        except Exception:
            self._connection.close()
            raise

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=20, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 20000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def _migrate(self) -> None:
        with self._lock:
            integrity = self._connection.execute("PRAGMA quick_check").fetchone()[0]
            if integrity != "ok":
                raise sqlite3.DatabaseError(f"SQLite integrity check failed: {integrity}")
            current = int(self._connection.execute("PRAGMA user_version").fetchone()[0])
            if current > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema {current} is newer than this bot supports ({SCHEMA_VERSION})."
                )
            existing_file = os.path.exists(self.path) and os.path.getsize(self.path) > 0
            if existing_file and current < SCHEMA_VERSION:
                backup_path = self.path + ".pre-migration.bak"
                if not os.path.exists(backup_path):
                    backup = sqlite3.connect(backup_path)
                    try:
                        self._connection.backup(backup)
                    finally:
                        backup.close()
                    logger.info("Created pre-migration SQLite backup.")

            existing_tables = {
                row[0] for row in self._connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            known_tables = {"state_snapshot", "file_records", "link_records", "app_settings",
                            "scheduled_message_deletions", "link_click_records",
                            "user_controls", "db_channels"}
            user_tables = existing_tables - {"sqlite_sequence"}
            if user_tables and not (user_tables & known_tables):
                backup_path = self.path + ".pre-migration.bak"
                if existing_file and not os.path.exists(backup_path):
                    backup = sqlite3.connect(backup_path)
                    try:
                        self._connection.backup(backup)
                    finally:
                        backup.close()
                raise RuntimeError(
                    "Existing SQLite file has an unrecognized schema. A backup was created; "
                    "refusing to modify it until the database is inspected."
                )

            expected_columns = {
                "state_snapshot": {"singleton_id", "revision", "payload", "updated_at"},
                "file_records": {
                    "id", "source_chat_id", "source_message_id", "archive_chat_id",
                    "archive_message_id", "media_type", "file_unique_id", "file_name",
                    "file_size", "caption", "uploader_id", "created_at",
                },
                "link_records": {"id", "payload", "link_type", "archive_message_id", "created_at"},
                "app_settings": {"namespace", "key", "value", "updated_at"},
                "scheduled_message_deletions": {"chat_id", "message_id", "delete_at", "created_at"},
            }
            for table_name in user_tables & expected_columns.keys():
                columns = {
                    row[1] for row in self._connection.execute(
                        f"PRAGMA table_info({table_name})"
                    )
                }
                if not expected_columns[table_name].issubset(columns):
                    backup_path = self.path + ".pre-migration.bak"
                    if existing_file and not os.path.exists(backup_path):
                        backup = sqlite3.connect(backup_path)
                        try:
                            self._connection.backup(backup)
                        finally:
                            backup.close()
                    raise RuntimeError(
                        f"Existing SQLite table {table_name!r} has an incompatible schema. "
                        "A backup was created; refusing to modify it."
                    )

            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS state_snapshot (
                    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                    revision INTEGER NOT NULL DEFAULT 0,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS file_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_chat_id INTEGER NOT NULL,
                    source_message_id INTEGER NOT NULL,
                    archive_chat_id INTEGER NOT NULL,
                    archive_message_id INTEGER NOT NULL UNIQUE,
                    media_type TEXT,
                    file_unique_id TEXT,
                    file_name TEXT,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    caption TEXT,
                    uploader_id INTEGER,
                    created_at TEXT NOT NULL,
                    UNIQUE(source_chat_id, source_message_id)
                );
                CREATE INDEX IF NOT EXISTS idx_file_records_unique
                    ON file_records(file_unique_id);
                CREATE TABLE IF NOT EXISTS link_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL UNIQUE,
                    link_type TEXT NOT NULL,
                    archive_message_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS app_settings (
                    namespace TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(namespace, key)
                );
                CREATE TABLE IF NOT EXISTS scheduled_message_deletions (
                    chat_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    delete_at REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(chat_id, message_id)
                );
                CREATE INDEX IF NOT EXISTS idx_scheduled_message_deletions_due
                    ON scheduled_message_deletions(delete_at);
                CREATE TABLE IF NOT EXISTS link_click_records (
                    payload TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    clicked_at TEXT NOT NULL,
                    PRIMARY KEY(payload, user_id)
                );
                CREATE INDEX IF NOT EXISTS idx_link_click_records_clicked_at
                    ON link_click_records(clicked_at);
                CREATE TABLE IF NOT EXISTS user_controls (
                    user_id INTEGER PRIMARY KEY,
                    banned INTEGER NOT NULL DEFAULT 0,
                    premium_expires_at TEXT,
                    premium_updated_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS db_channels (
                    singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1),
                    payload TEXT NOT NULL
                );
                """
            )
            # Additive migrations preserve all existing rows and link payloads.
            deletion_columns = {row[1] for row in self._connection.execute(
                "PRAGMA table_info(scheduled_message_deletions)"
            )}
            if "retrieval_link" not in deletion_columns:
                self._connection.execute(
                    "ALTER TABLE scheduled_message_deletions ADD COLUMN retrieval_link TEXT"
                )
            link_columns = {row[1] for row in self._connection.execute(
                "PRAGMA table_info(link_records)"
            )}
            if "archive_chat_id" not in link_columns:
                self._connection.execute("ALTER TABLE link_records ADD COLUMN archive_chat_id INTEGER")
            self._connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._connection.commit()

    def load_state(self) -> Optional[tuple[dict[str, Any], int]]:
        with self._lock:
            row = self._connection.execute(
                "SELECT payload, revision FROM state_snapshot WHERE singleton_id = 1"
            ).fetchone()
            if not row:
                return None
            data = json.loads(row["payload"])
            if not isinstance(data, dict):
                raise ValueError("SQLite state snapshot is not a JSON object")
            return data, int(row["revision"])

    def is_pristine(self) -> bool:
        """Return True only when the database contains no application rows.

        This is used solely to decide whether a first-run default state may be
        created. Checking every non-internal table prevents a missing snapshot
        from being mistaken for a new installation when other bot data exists.
        """
        with self._lock:
            tables = self._connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
            for row in tables:
                table_name = str(row["name"])
                quoted_name = '"' + table_name.replace('"', '""') + '"'
                exists = self._connection.execute(
                    f"SELECT 1 FROM {quoted_name} LIMIT 1"
                ).fetchone()
                if exists:
                    return False
        return True

    def save_state(self, state: dict[str, Any], revision: int) -> None:
        payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO state_snapshot(singleton_id, revision, payload, updated_at)
                VALUES(1, ?, ?, ?)
                ON CONFLICT(singleton_id) DO UPDATE SET
                    revision=excluded.revision,
                    payload=excluded.payload,
                    updated_at=excluded.updated_at
                """,
                (int(revision), payload, now),
            )

    def find_file(self, source_chat_id: int, source_message_id: int) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._connection.execute(
                """SELECT * FROM file_records
                   WHERE source_chat_id=? AND source_message_id=?""",
                (int(source_chat_id), int(source_message_id)),
            ).fetchone()
            return dict(row) if row else None

    def record_file(
        self, *, source_chat_id: int, source_message_id: int,
        archive_chat_id: int, archive_message_id: int,
        media_type: str = "", file_unique_id: str = "", file_name: str = "",
        file_size: int = 0, caption: str = "", uploader_id: Optional[int] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO file_records(
                    source_chat_id, source_message_id, archive_chat_id,
                    archive_message_id, media_type, file_unique_id, file_name,
                    file_size, caption, uploader_id, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_chat_id, source_message_id) DO UPDATE SET
                    archive_chat_id=excluded.archive_chat_id,
                    archive_message_id=excluded.archive_message_id,
                    media_type=excluded.media_type,
                    file_unique_id=excluded.file_unique_id,
                    file_name=excluded.file_name,
                    file_size=excluded.file_size,
                    caption=excluded.caption,
                    uploader_id=excluded.uploader_id
                """,
                (
                    int(source_chat_id), int(source_message_id), int(archive_chat_id),
                    int(archive_message_id), str(media_type or ""), str(file_unique_id or ""),
                    str(file_name or ""), max(0, int(file_size or 0)), str(caption or ""),
                    int(uploader_id) if uploader_id else None, now,
                ),
            )

    def record_link(self, payload: str, link_type: str, archive_message_id: int,
                    archive_chat_id: Optional[int] = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                """INSERT INTO link_records(payload, link_type, archive_message_id, created_at, archive_chat_id)
                   VALUES(?, ?, ?, ?, ?)
                   ON CONFLICT(payload) DO UPDATE SET
                       link_type=excluded.link_type,
                       archive_message_id=excluded.archive_message_id,
                       archive_chat_id=COALESCE(excluded.archive_chat_id, link_records.archive_chat_id)""",
                (str(payload), str(link_type), int(archive_message_id), now,
                 int(archive_chat_id) if archive_chat_id else None),
            )

    def get_link(self, payload: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._connection.execute(
                "SELECT payload, link_type, archive_message_id, archive_chat_id, created_at "
                "FROM link_records WHERE payload=?",
                (str(payload),),
            ).fetchone()
        return dict(row) if row else None

    def record_unique_link_click(self, payload: str, user_id: int, clicked_at=None) -> bool:
        stamp = clicked_at or datetime.now(timezone.utc)
        if isinstance(stamp, datetime):
            stamp = stamp.astimezone(timezone.utc).isoformat() if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc).isoformat()
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "INSERT OR IGNORE INTO link_click_records(payload, user_id, clicked_at) VALUES(?, ?, ?)",
                (str(payload), int(user_id), str(stamp)),
            )
            return cursor.rowcount > 0

    def get_link_click_summary(self) -> dict[str, Any]:
        with self._lock:
            total = self._connection.execute(
                "SELECT COUNT(*) FROM link_click_records"
            ).fetchone()[0]
            by_link = self._connection.execute(
                "SELECT payload AS _id, COUNT(*) AS unique_clicks FROM link_click_records "
                "GROUP BY payload ORDER BY unique_clicks DESC, payload ASC LIMIT 30"
            ).fetchall()
            recent = self._connection.execute(
                "SELECT payload, user_id, clicked_at FROM link_click_records "
                "ORDER BY clicked_at DESC LIMIT 20"
            ).fetchall()
            # The bot displays the peak hour in IST (UTC+05:30).
            peak = self._connection.execute(
                "SELECT CAST(strftime('%H', datetime(clicked_at, '+5 hours', '+30 minutes')) AS INTEGER) AS hour, "
                "COUNT(*) AS unique_clicks FROM link_click_records "
                "GROUP BY hour ORDER BY unique_clicks DESC, hour ASC LIMIT 1"
            ).fetchone()
        return {
            "total": int(total),
            "by_link": [dict(row) for row in by_link],
            "peak_hour": ({"_id": int(peak["hour"]), "unique_clicks": int(peak["unique_clicks"])}
                          if peak and peak["hour"] is not None else None),
            "recent": [dict(row) for row in recent],
        }

    def set_user_banned(self, user_id: int, banned: bool) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO user_controls(user_id, banned, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET banned=excluded.banned, updated_at=excluded.updated_at",
                (int(user_id), int(bool(banned)), now),
            )

    def is_user_banned(self, user_id: int) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT banned FROM user_controls WHERE user_id=?", (int(user_id),)
            ).fetchone()
        return bool(row and row["banned"])

    def set_user_premium(self, user_id: int, expires_at: Optional[datetime]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        expiry = None
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            expiry = expires_at.astimezone(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO user_controls(user_id, premium_expires_at, premium_updated_at, updated_at) "
                "VALUES(?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
                "premium_expires_at=excluded.premium_expires_at, "
                "premium_updated_at=excluded.premium_updated_at, updated_at=excluded.updated_at",
                (int(user_id), expiry, now, now),
            )

    def get_user_premium_expiry(self, user_id: int):
        with self._lock:
            row = self._connection.execute(
                "SELECT premium_expires_at FROM user_controls WHERE user_id=? "
                "AND premium_updated_at IS NOT NULL", (int(user_id),)
            ).fetchone()
        if not row or not row["premium_expires_at"]:
            return None
        value = datetime.fromisoformat(row["premium_expires_at"])
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    def is_user_premium(self, user_id: int) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT premium_expires_at, premium_updated_at FROM user_controls WHERE user_id=?",
                (int(user_id),)
            ).fetchone()
        if not row or not row["premium_updated_at"]:
            return False
        if row["premium_expires_at"] is None:
            return True
        expiry = datetime.fromisoformat(row["premium_expires_at"])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return expiry > datetime.now(timezone.utc)

    def list_premium_users(self) -> list[int]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            rows = self._connection.execute(
                "SELECT user_id FROM user_controls WHERE premium_updated_at IS NOT NULL "
                "AND (premium_expires_at IS NULL OR premium_expires_at>?) ORDER BY user_id",
                (now,)
            ).fetchall()
        return [int(row["user_id"]) for row in rows]

    def remove_user_premium(self, user_id: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE user_controls SET premium_expires_at=NULL, premium_updated_at=NULL, updated_at=? "
                "WHERE user_id=?", (now, int(user_id))
            )

    def set_db_channels(self, channels: dict[str, dict]) -> None:
        payload = json.dumps(channels or {}, ensure_ascii=False, separators=(",", ":"))
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO db_channels(singleton_id, payload) VALUES(1, ?) "
                "ON CONFLICT(singleton_id) DO UPDATE SET payload=excluded.payload",
                (payload,)
            )

    def get_db_channels(self) -> dict[str, dict]:
        with self._lock:
            row = self._connection.execute(
                "SELECT payload FROM db_channels WHERE singleton_id=1"
            ).fetchone()
        if not row:
            return {}
        try:
            value = json.loads(row["payload"])
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            logger.exception("Invalid SQLite archive-channel registry")
            return {}

    def get_app_setting(self, namespace: str, key: str, default: Any = None) -> Any:
        """Read an application setting stored outside the archive state snapshot."""
        with self._lock:
            row = self._connection.execute(
                "SELECT value FROM app_settings WHERE namespace=? AND key=?",
                (str(namespace), str(key)),
            ).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, json.JSONDecodeError):
            return default

    def get_app_settings(self, namespace: str) -> dict[str, Any]:
        """Read all settings for one namespace, decoding their JSON values."""
        with self._lock:
            rows = self._connection.execute(
                "SELECT key, value FROM app_settings WHERE namespace=?",
                (str(namespace),),
            ).fetchall()
        result: dict[str, Any] = {}
        for row in rows:
            try:
                result[str(row["key"])] = json.loads(row["value"])
            except (TypeError, json.JSONDecodeError):
                logger.warning("Ignoring malformed app setting %s/%s", namespace, row["key"])
        return result

    def set_app_setting(self, namespace: str, key: str, value: Any) -> None:
        """Persist one application setting without putting secrets in remote state."""
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                """INSERT INTO app_settings(namespace, key, value, updated_at)
                   VALUES(?, ?, ?, ?)
                   ON CONFLICT(namespace, key) DO UPDATE SET
                       value=excluded.value, updated_at=excluded.updated_at""",
                (str(namespace), str(key), encoded, now),
            )

    def schedule_message_deletion(self, chat_id: int, message_id: int, delete_at: float,
                                  retrieval_link: Optional[str] = None) -> None:
        """Persist a delivered-message deletion deadline; archive messages are never queued."""
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO scheduled_message_deletions(chat_id, message_id, delete_at, created_at, retrieval_link) "
                "VALUES(?, ?, ?, ?, ?) ON CONFLICT(chat_id, message_id) "
                "DO UPDATE SET delete_at=excluded.delete_at, "
                "retrieval_link=COALESCE(excluded.retrieval_link, scheduled_message_deletions.retrieval_link)",
                (int(chat_id), int(message_id), float(delete_at), now, retrieval_link),
            )

    def get_due_message_deletions(self, now: float, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                 "SELECT chat_id, message_id, delete_at, retrieval_link FROM scheduled_message_deletions "
                "WHERE delete_at<=? ORDER BY delete_at LIMIT ?",
                (float(now), max(1, min(1000, int(limit)))),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_scheduled_message_deletion(self, chat_id: int, message_id: int) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM scheduled_message_deletions WHERE chat_id=? AND message_id=?",
                (int(chat_id), int(message_id)),
            )

    def close(self) -> None:
        with self._lock:
            self._connection.close()
