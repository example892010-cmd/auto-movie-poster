# ANIFLIX File Store Bot — Edited Build Report

## Storage and preservation

- Runtime persistence uses SQLite. `MONGO_URI` and `MONGO_DB_NAME` are not required, and PyMongo is not a runtime dependency.
- The Telegram archive channel remains the actual media store. The edited-files patch does not include or overwrite `aniflix.sqlite3`, `bot_state_data.json`, or archive-channel messages.
- SQLite schema updates are additive. A pre-migration backup is made before schema upgrades; unknown or incompatible database schemas are rejected rather than reset.
- First deployment initializes default state only when the configured archive channel is reachable, the local state cache is absent and SQLite contains no application records.

## Auto caption and post generation

- Prefix-only captions: `@ANIFLIXANIMETAMIL - ` followed by the original filename without extension or uploader `@username` tags.
- The actual media filename is never renamed.
- Episode markers include standalone numbers (`01`, `1`, `05`), `EP01`, `Ep01`, `ep05`, `E01`, and combined season/episode forms such as `S01E05` or `S01 EP05`.
- Season-only names such as `S01` and `S02` are identified as seasons. A name without episode or season markers is treated as a movie.
- The default post template preserves the literal quality choices, derives audio, includes the generated batch link and formats the complete post in bold HTML. Telegram theme settings control text color.
- Multi-file posts show a first-to-last episode range.

## Retained workflows

The patch preserves the current bot's storage and deep-link workflow, batch manifest creation, existing FSUB and admin features, delivered-copy auto-delete scheduling, and the `/getlink` finalization quiet-period/lock handling for larger uploads. Original source uploads are removed only after the archive save and link generation succeed, as in the existing flow.

## Verification

- Full offline suite: 121 tests passed and 32 subtests passed using a temporary test-only Pyrogram compatibility shim because Pyrofork was unavailable in the offline build environment.
- Python compile check: `python -m compileall -q .` passed.
- SQLite migration smoke test on a disposable copy of the supplied baseline database passed; existing table row counts and sampled link payloads were preserved, schema version advanced to 3, and a pre-migration backup was created.
- No live Telegram login, message upload, channel post or Render deployment was run. Those require the user's credentials and Telegram permissions.
