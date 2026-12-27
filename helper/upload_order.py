"""Ordering helpers for /getlink upload sessions.

Messages forwarded together into a user's private chat are separate Telegram
updates.  Their private-chat message IDs provide a stable send order, so the
bot must sort by those IDs before copying anything to the archive.
"""

from typing import Any, Dict, Iterable, List


def sort_upload_messages(messages: Iterable[Any]) -> List[Any]:
    """Return unique Telegram messages in the order they arrived in the chat."""
    by_id: Dict[int, Any] = {}
    for message in messages:
        if message is None or getattr(message, "empty", False):
            continue
        message_id = int(getattr(message, "id", 0) or 0)
        if message_id <= 0:
            continue
        by_id[message_id] = message
    return [by_id[message_id] for message_id in sorted(by_id)]


def ordered_archive_message_ids(archived_by_source_id: Dict[int, int]) -> List[int]:
    """Build archive IDs in original private-chat message order."""
    ordered_ids = []
    for source_id in sorted(archived_by_source_id):
        archive_id = int(archived_by_source_id[source_id])
        if archive_id <= 0:
            raise ValueError("Archive message IDs must be positive")
        ordered_ids.append(archive_id)
    return ordered_ids


async def drain_upload_session(
    session: Dict[str, Any],
    archive_one,
    *,
    quiet_seconds: float = 5.0,
    poll_interval: float = 0.25,
) -> List[int]:
    """Archive a live /getlink queue until it has stayed quiet.

    Unlike taking one snapshot after a short delay, this keeps accepting new
    Telegram updates while earlier files are being archived.  Messages are
    selected by their private-chat message IDs, so late updates are still
    archived in the original order.  Failed IDs remain in the session for a
    later GENERATE LINK retry; successfully archived IDs are never copied
    again.  The caller owns the session's finish lock.
    """
    import asyncio

    lock = session.setdefault("status_lock", asyncio.Lock())
    attempted = set()
    failed = []
    loop = asyncio.get_running_loop()

    while True:
        message = None
        wait_for = 0.0
        async with lock:
            source_messages = session.setdefault("source_messages", {})
            archived = session.setdefault("archived", {})
            pending = [
                (int(message_id), item)
                for message_id, item in source_messages.items()
                if int(message_id) not in archived and int(message_id) not in attempted
            ]
            pending.sort(key=lambda pair: pair[0])

            if pending:
                session["status"] = "processing"
                message_id, message = pending[0]
                attempted.add(message_id)
            else:
                last_message_at = float(session.get("last_message_at", loop.time()))
                quiet_for = loop.time() - last_message_at
                if quiet_for >= quiet_seconds:
                    # This transition is atomic with queue insertion. A later
                    # update is explicitly rejected instead of silently lost.
                    session["status"] = "closing"
                    return failed
                session["status"] = "finalizing"
                wait_for = min(max(quiet_seconds - quiet_for, 0.01), poll_interval)

        if message is not None:
            message_id = int(getattr(message, "id", 0) or 0)
            try:
                archived_id = await archive_one(message)
                if not archived_id or int(archived_id) <= 0:
                    raise RuntimeError("Archive copy could not be verified")
                async with lock:
                    session.setdefault("archived", {})[message_id] = int(archived_id)
            except Exception:
                failed.append(message_id)
            continue

        await asyncio.sleep(wait_for)
