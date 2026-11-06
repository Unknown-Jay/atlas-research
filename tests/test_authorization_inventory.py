"""Prevent unclassified API surfaces from silently appearing in user mode."""
from types import SimpleNamespace

from app.main import app
from scripts.authorization_inventory import inventory, classify


def test_every_api_route_has_explicit_security_category():
    rows = inventory(app)
    assert len(rows) >= 100
    assert ('GET', '/api/admin/status', 'owner-session') in rows
    assert ('GET', '/api/access/session', 'individual-session') in rows
    assert all(category for _, _, category in rows)
    assert ('GET', '/api/projects/{project_id}/background-jobs', 'project-scoped') in rows
    # Check independently against FastAPI's expanded OpenAPI schema.
    # This catches omitted included-router endpoints on framework upgrades.
    documented = {
        (method.upper(), path)
        for path, operations in app.openapi()['paths'].items()
        if path.startswith('/api/')
        for method in operations
        if method.upper() in {'GET', 'POST', 'PUT', 'PATCH', 'DELETE'}
    }
    classified = {(method, path) for method, path, _ in rows}
    assert documented <= classified


def test_inventory_excludes_unknown_endpoint_until_policy_review():
    assert classify('/api/new-global-export') is None
    assert classify('/api/transforms/catalog') == 'provider-or-catalog'
    assert classify('/api/admin/status') == 'owner-session'
    assert classify('/api/projects/{project_id}/sources') == 'project-scoped'


def test_inventory_descends_lazy_included_routers():
    """FastAPI >=0.137 no longer flattens include_router() in app.routes."""
    leaf = SimpleNamespace(path='/api/admin/status', methods={'GET'})
    inner = SimpleNamespace(routes=[leaf])
    included = SimpleNamespace(original_router=inner,
                               include_context=SimpleNamespace(prefix=''))
    fake_app = SimpleNamespace(routes=[included])
    assert inventory(fake_app) == [('GET', '/api/admin/status', 'owner-session')]


def test_inventory_preserves_nested_router_prefixes():
    leaf = SimpleNamespace(path='/status', methods={'GET'})
    inner = SimpleNamespace(routes=[leaf])
    included = SimpleNamespace(original_router=inner,
                               include_context=SimpleNamespace(prefix='/api/admin'))
    fake_app = SimpleNamespace(routes=[included])
    assert inventory(fake_app) == [('GET', '/api/admin/status', 'owner-session')]


def test_inventory_refuses_unknown_route_wrappers():
    fake_app = SimpleNamespace(routes=[object()])
    import pytest
    with pytest.raises(ValueError, match='Unsupported FastAPI route object'):
        inventory(fake_app)
