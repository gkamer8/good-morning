"""One-off migration (v1.2.x -> v1.3.0): move briefing audio from disk into MinIO.

Before v1.3.0, finished briefings were saved under data/audio/ and briefings.audio_filename
held the bare file name. From v1.3.0 audio lives in MinIO under briefings/ and audio_filename
holds that key. This copies each old file into MinIO and points its row at the new key, one
row at a time, so it can be run again if it stops partway. The files on disk are left in
place; delete data/audio/ once old briefings play from the app.

Run inside the running app container (it has the MinIO settings) while nothing is generating:
    docker cp scripts/migrations/2026-12-06-briefing-audio-to-minio.py morning-drive:/tmp/
    docker exec -e PYTHONPATH=/app morning-drive python /tmp/2026-12-06-briefing-audio-to-minio.py
"""

import asyncio
import sqlite3
from pathlib import Path

from src.storage.minio_storage import get_minio_storage

DATABASE = Path("/app/data/morning_drive.db")
AUDIO_DIR = Path("/app/data/audio")
PREFIX = "briefings/"


async def main() -> None:
    storage = get_minio_storage()
    db = sqlite3.connect(DATABASE)
    rows = db.execute(
        "SELECT id, audio_filename FROM briefings "
        "WHERE audio_filename != '' AND audio_filename NOT LIKE 'briefings/%'"
    ).fetchall()
    for briefing_id, filename in rows:
        key = PREFIX + filename
        await storage.upload_file(AUDIO_DIR / filename, key, content_type="audio/mpeg")
        db.execute("UPDATE briefings SET audio_filename = ? WHERE id = ?", (key, briefing_id))
        db.commit()
    print(f"Moved audio for {len(rows)} briefings into MinIO under {PREFIX}")


asyncio.run(main())
