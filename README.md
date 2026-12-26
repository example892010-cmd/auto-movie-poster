# ANIFLIX File Store Bot — SQLite-only build

ANIFLIX remains the primary bot. This build keeps the existing Telegram archive-channel storage, original commands, batch manifests, FSUB workflow, Admin Panel and delivery behavior, while switching application persistence to local SQLite and correcting the delivered-message auto-delete queue.

## Storage model

- Telegram archive channels continue to hold the actual media.
- SQLite stores bot state, app settings, file/link metadata, user controls, archive-channel registry, link-click statistics and scheduled delivered-message deletions.
- The existing `aniflix.sqlite3` file is retained and migrated additively. Existing tables and rows are not dropped.
- The pinned `#ANIFLIX_STATE_STORE_V1#` archive-channel state message and `bot_state_data.json` remain recovery sources.
- The bot does not bulk-delete, migrate, renumber or recreate archive-channel messages.
- MongoDB code, environment variables, dependencies and migration utilities have been removed.

## Required environment variables

Only these six variables are required:

```env
API_ID=
API_HASH=
BOT_TOKEN=
OWNER_ID=
ADMIN_ID=
DB_CHANNEL=
```

`DB_CHANNEL` is the Telegram archive channel ID (normally begins with `-100`). FSUB channels and additional archive channels remain managed from the Admin Panel.

Optional settings:

```env
ADMINS=
PORT=10000
SQLITE_PATH=aniflix.sqlite3
SESSION_NAME=aniflix_file_store
BATCH_USER_SESSION_STRING=
```

Do not add `MONGO_URI` or `MONGO_DB_NAME`.

## Delivered-file auto-delete

The persistent queue stores each recipient chat ID, delivered message ID, deadline and optional retrieval link in SQLite. The recipient ID is used as a fallback when Pyrogram's returned copied-message object does not contain a hydrated chat object. The worker starts on bot startup, checks due jobs every 10 seconds, retries temporary Telegram failures without discarding the job, and deletes only the delivered copies and their warning message. Archive-channel source messages are never queued by this feature.

Configure the timer and warning text in **Admin Panel → Auto Delete**. The warning supports `{time}` and `{minutes}`. The timer range remains 30 minutes to 24 hours.

## Render deployment

- Build: `pip install --no-cache-dir -r requirements.txt`
- Start: `python main.py`
- Health endpoint: `/health`
- Runtime: Python 3.11

**Render Free storage limitation:** SQLite is a local database file. Render Free does not provide a persistent disk, so the local SQLite file can be reset when the service is replaced/redeployed. The pinned Telegram state snapshot helps recover core bot state, but it does not replace a persistent disk for every SQLite table (for example, pending auto-delete jobs, analytics and app settings). For durable SQLite storage across redeploys, use a host with a persistent volume or attach a persistent disk where available. This does not require MongoDB.

## Checks

```bash
pip install --no-cache-dir -r requirements.txt
python -m compileall -q .
python -m pytest -q
```

A live Telegram test still requires your own bot token, API credentials, archive-channel permissions and a test user chat. Local automated tests cannot verify Telegram's live delete permissions.
