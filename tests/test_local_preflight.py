"""Local configuration checks do not log or reuse developer secrets."""
import pytest
from scripts.local_preflight import validate


def env():
    return {'POSTGRES_PASSWORD': 'p' * 30, 'ATLAS_API_TOKEN': 't' * 30}


def test_unique_strong_secrets_required():
    assert validate(env()) == []
    weak = env(); weak['POSTGRES_PASSWORD'] = 'weak'
    with pytest.raises(ValueError):
        validate(weak)
    same = env(); same['ATLAS_API_TOKEN'] = same['POSTGRES_PASSWORD']
    with pytest.raises(ValueError):
        validate(same)
    placeholder = env(); placeholder['POSTGRES_PASSWORD'] = 'replace_with_' + 'a' * 32
    with pytest.raises(ValueError):
        validate(placeholder)


def test_paid_or_unattended_features_get_visible_notices():
    settings = env()
    settings.update({'ATLAS_ALLOW_BILLABLE_LOOKUPS':'1', 'ATLAS_MONITORING_ENABLED':'1',
                     'ATLAS_AI_PROVIDER':'openai'})
    notices = validate(settings)
    assert len(notices) == 3
    assert all('secret' not in line.lower() for line in notices)


def test_payload_override_is_bounded():
    settings = env(); settings['ATLAS_MAX_API_BODY_BYTES'] = '1'
    with pytest.raises(ValueError):
        validate(settings)
    settings['ATLAS_MAX_API_BODY_BYTES'] = '65536'
    assert validate(settings) == []


def test_owner_portal_preflight_rejects_missing_hash_and_warns_about_local_cookie():
    from app.admin_security import password_hash
    settings = env()
    settings['ATLAS_ADMIN_ENABLED'] = '1'
    with pytest.raises(ValueError, match='ATLAS_ADMIN_PASSWORD_HASH'):
        validate(settings)
    settings['ATLAS_ADMIN_PASSWORD_HASH'] = password_hash('test-owner-passphrase-for-config')
    notes = validate(settings)
    assert len(notes) == 1 and 'localhost' in notes[0]
    settings['ATLAS_ADMIN_COOKIE_SECURE'] = '1'
    assert validate(settings) == []


def test_individual_user_mode_requires_owner_and_disables_shared_token_bypass_notice():
    from app.admin_security import password_hash
    value = env(); value['ATLAS_ACCESS_MODE'] = 'users'
    with pytest.raises(ValueError, match='owner portal'):
        validate(value)
    value['ATLAS_ADMIN_ENABLED'] = '1'
    value['ATLAS_ADMIN_PASSWORD_HASH'] = password_hash('owner-passphrase-for-user-mode-test')
    messages = validate(value)
    assert any('shared API token will not bypass' in m for m in messages)
    value['ATLAS_REQUIRE_TOKEN'] = '0'
    with pytest.raises(ValueError, match='ATLAS_REQUIRE_TOKEN'):
        validate(value)
    value['ATLAS_ACCESS_MODE'] = 'unsafe'
    with pytest.raises(ValueError, match='ATLAS_ACCESS_MODE'):
        validate(value)
