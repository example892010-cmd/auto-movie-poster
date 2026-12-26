# FSUB state compatibility

FSUB channel configuration and request statistics live inside the versioned ANIFLIX state snapshot stored in SQLite, with the pinned Telegram state message and `bot_state_data.json` retained as recovery sources.

Do not delete `fsub_join_requests` or `fsub_stats` during a migration. A channel removal action removes only that channel's own active configuration and channel-specific records through the existing Admin Panel operation. It does not modify archive files, link records or user data.

The original pinned `#ANIFLIX_STATE_STORE_V1#` Telegram message remains a compatibility/recovery source on the original `DB_CHANNEL`.
