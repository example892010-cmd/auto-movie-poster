# ANIFLIX SQLite-only update report

## Changes in this build

- Replaced the MongoDB-backed state adapter with `SQLiteStore`.
- Removed `pymongo`, the MongoDB adapter and the SQLite-to-Mongo migration utility.
- Removed MongoDB environment variables from `.env.example` and `render.yaml`.
- Expanded SQLite to implement the existing runtime database interface: link lookup, click analytics, user bans, premium expiry, archive-channel registry, app settings and persistent deletion jobs.
- Added SQLite migration columns for `archive_chat_id` and `retrieval_link` without dropping existing rows.
- Fixed delivered-message auto-delete scheduling to use the recipient's private chat ID as a fallback when the copied Telegram `Message` has no hydrated `chat` object.
- Persisted the retrieval link alongside each deletion job so a post-deletion retrieval notice can still be sent.
- Kept archive-channel messages outside the delivery auto-delete queue.

## Verification

- Python source compilation: completed.
- SQLite store and scheduled-deletion tests: completed.
- Full test discovery could not run in this build environment because Pyrogram/Pyrofork is not installed and package-index access is unavailable. The dependency is pinned in `requirements.txt` for Render installation.
- No live Telegram credentials were available, so real message deletion and archive-channel delivery cannot be honestly certified here.

## Deployment note

Render Free has an ephemeral filesystem. The SQLite database can be lost on service replacement/redeploy. Use a persistent-volume host for durable SQLite persistence. The Telegram state snapshot is retained as a recovery mechanism, but does not back up all SQLite tables.
