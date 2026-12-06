-- One-off migration for databases from before the January 2026 refactor (v1.2.x -> v1.3.0).
--
-- Run once against morning_drive.db with the app stopped, after backing the database up.
-- From the backend/ directory of a checkout on the server:
--
--   docker compose -f ~/morning-drive/docker-compose.prod.yml stop morning-drive
--   docker run --rm -v morning-drive-data:/app/data -v "$PWD/scripts/migrations:/migrations:ro" \
--     --entrypoint python usaiinc/morning-drive:1.3.0 -c "import sqlite3; \
--     sqlite3.connect('/app/data/morning_drive.db').executescript( \
--     open('/migrations/2026-12-06-settings-voice-key.sql').read())"
--   docker compose -f ~/morning-drive/docker-compose.prod.yml up -d

BEGIN;

-- news_topics held the same NewsSection values under its old name.
ALTER TABLE user_settings RENAME COLUMN news_topics TO news_sections;

-- tts_provider + voice_id became one key into VOICES (src/audio/tts/voice.py),
-- for example 'chatterbox' + 'austin' -> 'chatterbox_austin'.
ALTER TABLE user_settings ADD COLUMN voice_key VARCHAR(100);
UPDATE user_settings SET voice_key = tts_provider || '_' || voice_id;
ALTER TABLE user_settings DROP COLUMN tts_provider;
ALTER TABLE user_settings DROP COLUMN voice_id;

-- Music pieces are no longer tied to days of the year. These NOT NULL columns
-- have no default, so new uploads would fail while they exist.
ALTER TABLE music_pieces DROP COLUMN day_of_year_start;
ALTER TABLE music_pieces DROP COLUMN day_of_year_end;

COMMIT;
