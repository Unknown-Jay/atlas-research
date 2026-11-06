"""List user-mode API policy categories and fail on endpoints without a policy.

Run: python -m scripts.authorization_inventory
This is a static route inventory and does NOT replace negative-access tests.
"""
from __future__ import annotations

from app.access_control import USER_GLOBAL_READ_PATHS


PUBLIC = frozenset({'/api/health', '/api/ready', '/api/access/mode'})


def classify(path: str) -> str | None:
    if path in PUBLIC:
        return 'public-health-or-mode'
    if path.startswith('/api/admin/'):
        return 'owner-session'
    if path.startswith('/api/access/'):
        return 'individual-session'
    if path == '/api/projects':
        return 'case-collection'
    if path.startswith('/api/projects/{project_id}'):
        return 'project-scoped'
    if path.startswith('/api/transforms/'):
        return 'provider-or-catalog'
    if path in USER_GLOBAL_READ_PATHS:
        return 'authenticated-global-read'
    return None


def inventory(app) -> list[tuple[str, str, str]]:
    rows = []
    for route in app.routes:
        path = getattr(route, 'path', '')
        if not path.startswith('/api/'):
            continue
        category = classify(path)
        if category is None:
            raise ValueError(f'Unclassified API route: {path}')
        methods = ','.join(sorted((getattr(route, 'methods', None) or {'GET'}) - {'HEAD', 'OPTIONS'}))
        rows.append((methods, path, category))
    return sorted(rows)


def main():
    from app.main import app
    for method, path, classification in inventory(app):
        print(f'{method:18} {classification:28} {path}')
    print(f'Classified {len(inventory(app))} API routes')


if __name__ == '__main__':
    main()
