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


def _route_entries(routes, prefix: str = ''):
    """Traverse both flattened and lazily included FastAPI router trees.

    FastAPI 0.137+ leaves included routers as `_IncludedRouter` wrappers,
    which have no `.path`. Silently skipping them would omit their security
    policies from the inventory. In older versions the same routes are flat.
    """
    for route in routes:
        included = getattr(route, 'original_router', None)
        if included is not None:
            context = getattr(route, 'include_context', None)
            child_prefix = getattr(context, 'prefix', '') or ''
            yield from _route_entries(included.routes, prefix + child_prefix)
            continue
        nested = getattr(route, 'routes', None)
        if nested is not None:
            yield from _route_entries(nested, prefix + (getattr(route, 'path', '') or ''))
            continue
        path = getattr(route, 'path', None)
        if path is None:
            # A future framework change must not silently remove endpoints
            # from a security inventory.
            raise ValueError(f'Unsupported FastAPI route object: {type(route).__name__}')
        yield prefix + path, route


def inventory(app) -> list[tuple[str, str, str]]:
    rows = []
    for path, route in _route_entries(app.routes):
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
