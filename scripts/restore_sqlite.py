#!/usr/bin/env python3
"""Restore a SQLite snapshot into a file. Stop the Atlas server first."""
import argparse
import os
from pathlib import Path
import sqlite3
import tempfile


def restore_sqlite(source: Path, target: Path, *, overwrite: bool):
    if not source.is_file() or not source.name.endswith(".sqlite3"):
        raise ValueError("Supply an existing .sqlite3 backup")
    if target.exists() and not overwrite:
        raise FileExistsError("Destination exists. Stop Atlas and pass --overwrite to replace it")
    # A running server may have SQLite -wal/-shm sidecars, which could replay
    # obsolete transactions on the restored database. Refuse unsafe replacement.
    if overwrite and any(Path(str(target) + suffix).exists() for suffix in ("-wal", "-shm")):
        raise RuntimeError("SQLite WAL/SHM sidecars exist. Stop Atlas and inspect/remove stale sidecars before restore")
    target.parent.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    fd, tmp=tempfile.mkstemp(prefix=".atlas-restore-", dir=target.parent)
    os.close(fd)
    try:
        with sqlite3.connect(f"file:{source.resolve()}?mode=ro", uri=True) as src:
            if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Invalid SQLite backup")
            with sqlite3.connect(tmp) as dst:
                src.backup(dst)
        os.chmod(tmp, 0o600)
        if target.exists() and not overwrite:
            raise FileExistsError("Destination exists")
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"Restored {source} to {target}. Start Atlas after verifying database settings.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("backup",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--overwrite",action="store_true",help="Explicitly allow replacing an existing database")
    args=p.parse_args()
    restore_sqlite(args.backup,args.destination,overwrite=args.overwrite)
