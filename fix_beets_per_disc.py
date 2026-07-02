#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import sqlite3
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Renumber beets track numbers per disc in the SQLite library."
    )
    parser.add_argument(
        "db",
        type=Path,
        help="Path to beets library.db",
    )
    parser.add_argument(
        "--album",
        help="Only process albums whose album name exactly matches this value",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show proposed changes without writing anything",
    )
    args = parser.parse_args()

    db_path = args.db.expanduser().resolve()
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")

    backup_path = db_path.with_suffix(db_path.suffix + ".bak")
    if not args.dry_run:
        shutil.copy2(db_path, backup_path)
        print(f"Backup written: {backup_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    # Conservative sanity checks.
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(items)")}
    required = {"id", "album_id", "album", "disc", "track"}
    missing = required - cols
    if missing:
        raise SystemExit(f"items table missing expected columns: {sorted(missing)}")

    where = "WHERE album = ?" if args.album else ""
    params: list[str] = [args.album] if args.album else []

    preview_sql = f"""
    WITH renumbered AS (
        SELECT
            id,
            album,
            disc,
            track AS old_track,
            ROW_NUMBER() OVER (
                PARTITION BY album_id, disc
                ORDER BY track, id
            ) AS new_track
        FROM items
        {where}
    )
    SELECT id, album, disc, old_track, new_track
    FROM renumbered
    WHERE old_track != new_track
    ORDER BY album, disc, old_track, id
    """

    changes = list(conn.execute(preview_sql, params))
    if not changes:
        print("No changes needed.")
        return 0

    print(f"Planned changes: {len(changes)} tracks")
    # for row in changes[:20]:
    for row in changes:
        print(
            f'{row["album"]!r} disc {row["disc"]}: '
            f'{row["old_track"]} -> {row["new_track"]}'
        )
    # if len(changes) > 20:
    #     print(f"... and {len(changes) - 20} more")

    if args.dry_run:
        return 0

    update_sql = f"""
    WITH renumbered AS (
        SELECT
            id,
            ROW_NUMBER() OVER (
                PARTITION BY album_id, disc
                ORDER BY track, id
            ) AS new_track
        FROM items
        {where}
    )
    UPDATE items
    SET track = (
        SELECT new_track
        FROM renumbered
        WHERE renumbered.id = items.id
    )
    WHERE id IN (
        SELECT id
        FROM renumbered
        WHERE new_track != items.track
    )
    """

    with conn:
        conn.execute(update_sql, params)

    print("Database updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
