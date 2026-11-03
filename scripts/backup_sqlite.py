#!/usr/bin/env python3
"""Consistent SQLite online backup using SQLite's backup API (not a file copy).

Requires a SQLite DATABASE_URL or --database. Do NOT use for PostgreSQL.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

from sqlalchemy.engine import make_url


def source_database(explicit: str | None):
    if explicit:
        return Path(explicit).expanduser().resolve()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.database import DATABASE_URL
    parsed = make_url(DATABASE_URL)
    if parsed.get_backend_name() != "sqlite" or not parsed.database or parsed.database == ":memory:":
        raise ValueError("Only file-backed SQLite is supported; use scripts/backup_postgres.sh for PostgreSQL")
    return Path(parsed.database).expanduser().resolve()


def backup_sqlite(source: Path, target_dir: Path):
    if not source.is_file():
        raise FileNotFoundError(f"Database not found: {source}")
    os.umask(0o077)
    target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target_dir.chmod(0o700)
    destination = target_dir / ("atlas-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".sqlite3")
    fd, tmp_path = tempfile.mkstemp(prefix=".atlas-backup-", suffix=".tmp", dir=target_dir)
    os.close(fd)
    try:
        # SQLite backup API safely snapshots a live database, including WAL state.
        with sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=20) as src:
            with sqlite3.connect(tmp_path, timeout=20) as dest:
                src.backup(dest, pages=64, sleep=0.1)
        with sqlite3.connect(tmp_path) as check:
            if check.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup integrity validation failed")
        os.chmod(tmp_path, 0o600)
        if destination.exists():
            raise FileExistsError(f"Backup already exists: {destination}")
        os.replace(tmp_path, destination)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
    sha256=hashlib.sha256(destination.read_bytes()).hexdigest()
    return destination, sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="Override source SQLite database filename")
    parser.add_argument("--output", default="backups", help="Directory for private backups")
    args=parser.parse_args()
    target, digest=backup_sqlite(source_database(args.database), Path(args.output).resolve())
    print(f"Created {target}\nSHA256 {digest}")


if __name__=="__main__":
    main()
