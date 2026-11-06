"""Prevent unclassified API surfaces from silently appearing in user mode."""
from app.main import app
from scripts.authorization_inventory import inventory, classify


def test_every_api_route_has_explicit_security_category():
    rows = inventory(app)
    assert len(rows) >= 50
    assert all(category for _, _, category in rows)
    assert ('GET', '/api/projects/{project_id}/background-jobs', 'project-scoped') in rows


def test_inventory_excludes_unknown_endpoint_until_policy_review():
    assert classify('/api/new-global-export') is None
    assert classify('/api/transforms/catalog') == 'provider-or-catalog'
    assert classify('/api/admin/status') == 'owner-session'
    assert classify('/api/projects/{project_id}/sources') == 'project-scoped'
