"""Validate staging configuration without printing credentials or contacting providers."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import stat

IMAGE_RE = re.compile(r"^ghcr\.io/[a-z0-9][a-z0-9._/-]*@sha256:[a-f0-9]{64}$")
LOCAL_IMAGE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9./:_-]*$")


def read_env(path: Path, *, require_private: bool = True) -> dict[str, str]:
    if not path.is_file():
        raise ValueError(f"Staging env file not found: {path}")
    if require_private and os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError(f"Set private permissions first: chmod 600 {path}")
    result: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            raise ValueError(f"Invalid staging env line {line_number}")
        key, value = stripped.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid staging variable name on line {line_number}")
        if key in result:
            raise ValueError(f"Duplicate staging variable: {key}")
        result[key] = value.strip().strip('"').strip("'")
    return result


def validate(env: dict[str, str], mode: str, image_override: str | None = None,
             dev_env: dict[str, str] | None = None) -> int:
    password = env.get("POSTGRES_PASSWORD", "")
    token = env.get("ATLAS_API_TOKEN", "")
    if len(password) < 24 or len(token) < 24:
        raise ValueError("Staging database password and API token must each be at least 24 characters")
    if password == token or any("replace_with" in s.lower() or "your_" in s.lower() for s in (password, token)):
        raise ValueError("Replace example staging secrets with two different random values")
    if dev_env:
        if password in (dev_env.get("POSTGRES_PASSWORD"), dev_env.get("ATLAS_API_TOKEN")) or token in (dev_env.get("ATLAS_API_TOKEN"), dev_env.get("POSTGRES_PASSWORD")):
            raise ValueError("Staging credentials must differ from local development credentials")
    if env.get("ATLAS_MONITORING_ENABLED", "0") != "0" or env.get("ATLAS_ALLOW_BILLABLE_LOOKUPS", "0") != "0":
        raise ValueError("Staging must disable unattended monitoring and billable lookups")
    if any(k in env and env[k] for k in ("ATLAS_HUNTER_API_KEY", "ATLAS_VIRUSTOTAL_API_KEY", "ATLAS_URLSCAN_API_KEY", "ATLAS_TWILIO_API_KEY", "ATLAS_TWILIO_API_SECRET", "OPENAI_API_KEY")):
        raise ValueError("Do not configure live provider credentials in staging")
    port_string = env.get("ATLAS_STAGING_PORT", "18080")
    if not port_string.isdecimal() or not (1024 <= int(port_string) <= 65535):
        raise ValueError("ATLAS_STAGING_PORT must be an unprivileged numeric TCP port")
    image = image_override or env.get("ATLAS_STAGING_IMAGE", "")
    if mode == "remote":
        if not IMAGE_RE.fullmatch(image):
            raise ValueError("Remote deployments require a ghcr.io/...@sha256:<64 hex> image reference")
    elif not LOCAL_IMAGE_RE.fullmatch(image):
        raise ValueError("ATLAS_STAGING_IMAGE must be a valid local image reference")
    return int(port_string)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env.staging")
    parser.add_argument("--mode", choices=("local", "remote"), default="local")
    parser.add_argument("--image", default=None)
    parser.add_argument("--print-port", action="store_true")
    args = parser.parse_args()
    try:
        env = read_env(Path(args.env_file))
        dev_path = Path(args.env_file).parent / ".env"
        dev_env = read_env(dev_path, require_private=False) if dev_path.is_file() else None
        port = validate(env, args.mode, args.image, dev_env)
    except ValueError as exc:
        parser.exit(2, f"Staging preflight: {exc}\n")
    print(port if args.print_port else "Staging configuration validated (secrets not displayed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
