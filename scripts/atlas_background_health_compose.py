"""Apply v0.33.1 role-specific health checks to local Compose safely.

The initial v0.32.1.1 fix disabled the inherited web health check using
``test: ["NONE"]``. This helper replaces only that interim override. It is
purposefully conservative about YAML layout and any custom health check.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROLES = ('worker', 'scheduler')


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(' '))


def _probe(role: str) -> list[str]:
    return [
        '    healthcheck:\n',
        f'      test: ["CMD", "python", "-m", "app.background_healthcheck", "--role", "{role}"]\n',
        '      interval: 30s\n',
        '      timeout: 5s\n',
        '      retries: 3\n',
        '      start_period: 120s\n',
    ]


def updated_compose(text: str) -> str:
    """Return minimally modified Compose YAML; raise on unfamiliar structure."""
    if not re.search(r'^services:\s*$', text, re.M):
        raise ValueError('No top-level services mapping found')
    lines = text.splitlines(keepends=True)
    newline = '\r\n' if '\r\n' in text else '\n'
    for role in ROLES:
        matches = [i for i, line in enumerate(lines)
                   if re.fullmatch(r'  ' + role + r':\s*(?:#.*)?', line.rstrip('\r\n'))]
        if len(matches) != 1:
            raise ValueError(f'Expected exactly one services.{role} block')
        begin = matches[0] + 1
        end = next((i for i in range(begin, len(lines)) if lines[i].strip()
                    and not lines[i].lstrip().startswith('#') and _indent(lines[i]) <= 2), len(lines))
        health = [i for i in range(begin, end) if lines[i].startswith('    healthcheck:')]
        if len(health) > 1:
            raise ValueError(f'Multiple health checks in services.{role}')
        rendered = [line.replace('\n', newline) for line in _probe(role)]
        if health:
            start = health[0]
            stop = next((i for i in range(start + 1, end) if lines[i].strip()
                         and not lines[i].lstrip().startswith('#') and _indent(lines[i]) <= 4), end)
            existing = ''.join(lines[start:stop])
            if 'app.background_healthcheck' in existing and f'"{role}"' in existing:
                continue
            if not re.search(r'^\s+test:\s*\[\s*["\']NONE["\']\s*\]\s*$', existing, re.M):
                raise ValueError(f'services.{role} already has a nonstandard health check; refusing replacement')
            lines[start:stop] = rendered
        else:
            # A role without an override still inherits the web HTTP probe.
            # Insert under the role header, leaving other service keys untouched.
            lines[begin:begin] = rendered
    return ''.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true')
    group.add_argument('--apply', action='store_true')
    parser.add_argument('--file', default='compose.yaml')
    args = parser.parse_args(argv)
    target = Path(args.file).resolve()
    original = target.read_text(encoding='utf-8')
    candidate = updated_compose(original)
    if candidate == original:
        print('Background role health checks already configured')
        return 0
    if args.check:
        print('Compose contains the old/inherited probes; safe role-specific change available')
        return 0
    # Validate candidate before touching the tracked Compose file. The temp
    # file is created alongside compose.yaml to preserve relative build paths.
    fd, name = tempfile.mkstemp(prefix='.atlas-health-', suffix='.yaml', dir=target.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(candidate)
        try:
            result = subprocess.run(['docker', 'compose', '-f', name, 'config', '--quiet'],
                                    cwd=target.parent, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError('Docker Compose validation unavailable') from exc
        if result.returncode:
            raise RuntimeError('Candidate Compose configuration failed validation; original unchanged')
        os.chmod(name, target.stat().st_mode & 0o777)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    print('Updated compose.yaml: role-specific worker/scheduler heartbeat probes enabled')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
