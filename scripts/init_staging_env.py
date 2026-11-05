"""Initialize independent, high-entropy local staging credentials without echoing them."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets


def initialize(path: Path, port: int = 18080) -> None:
    if not 1024 <= port <= 65535:
        raise ValueError("Select an unprivileged staging TCP port")
    password = secrets.token_urlsafe(36)
    token = secrets.token_urlsafe(36)
    data = ("# Atlas staging: do not commit or share this file.\n"
            "ATLAS_STAGING_IMAGE=atlas-research:staging-local\n"
            f"ATLAS_STAGING_PORT={port}\n"
            f"POSTGRES_PASSWORD={password}\n"
            f"ATLAS_API_TOKEN={token}\n"
            "ATLAS_MONITORING_ENABLED=0\n"
            "ATLAS_ALLOW_BILLABLE_LOOKUPS=0\n")
    # O_EXCL prevents accidentally overwriting existing credentials/database access.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            stream.write(data)
        os.chmod(path, 0o600)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=".env.staging")
    parser.add_argument("--port", type=int, default=18080)
    args = parser.parse_args()
    try:
        initialize(Path(args.output), args.port)
    except (FileExistsError, ValueError, PermissionError) as exc:
        parser.exit(2, f"Cannot initialize staging credentials: {exc}\n")
    print(f"Created {args.output} with independent credentials (mode 0600). Values were not printed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
