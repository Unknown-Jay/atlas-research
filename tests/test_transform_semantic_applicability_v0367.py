"""v0.36.7: provider-specific eligibility, rejection explanations, no provider calls."""

from app import transform_hub as hub


def status(transform_id, kind, value):
    return hub.applicability(hub.ADAPTERS[transform_id].manifest, kind, value)


def test_github_rejects_other_social_network_handle_formats():
    assert status('github', 'Username', 'alice')[0] == 'ready'
    assert status('github', 'Username', 'alice-dev')[0] == 'ready'
    for invalid in ('alice.bsky.social', 'alice@domain.social', '-alice', 'alice-', 'a' * 40):
        result, reason = status('github', 'Username', invalid)
        assert result == 'invalid', (invalid, reason)
        assert reason


def test_gitlab_usernames_have_provider_specific_separators():
    assert status('gitlab', 'Username', 'alice.dev')[0] == 'ready'
    assert status('gitlab', 'Username', 'alice_2026')[0] == 'ready'
    assert status('gitlab', 'Username', 'alice..dev')[0] == 'invalid'
    assert status('gitlab', 'Username', 'alice-')[0] == 'invalid'


def test_bluesky_handles_need_domain_syntax():
    assert status('bluesky', 'Username', 'alice.bsky.social')[0] == 'ready'
    assert status('bluesky', 'Username', '@alice.bsky.social')[0] == 'ready'
    assert status('bluesky', 'Username', 'alice')[0] == 'invalid'
    assert status('bluesky', 'Username', 'https://bsky.app/profile/alice')[0] == 'invalid'


def test_mastodon_handles_require_account_and_valid_instance():
    assert status('mastodon', 'Username', 'alice@mastodon.social')[0] == 'ready'
    assert status('mastodon', 'Username', '@alice@mastodon.social')[0] == 'ready'
    assert status('mastodon', 'Username', 'alice')[0] == 'invalid'
    assert status('mastodon', 'Username', 'alice@localhost')[0] == 'invalid'


def test_country_resolution_stays_review_required_but_malformed_inputs_fail():
    for provider in ('ucdp_one_sided_violence', 'acled_country_events',
                     'worldbank_structural_indicators', 'unhcr_refugee_population'):
        assert status(provider, 'Place', 'Ukraine')[0] == 'needs_review'
        assert status(provider, 'Place', "Côte d'Ivoire")[0] == 'needs_review'
        for invalid in ('https://example.org', '12345', 'Ukraine/2026', 'a@example.org'):
            assert status(provider, 'Place', invalid)[0] == 'invalid'


def test_invalid_examples_are_bounded_and_explain_rejection():
    nodes = [{'id': str(i), 'type': 'Username', 'label': 'not.github.handle'}
             for i in range(20)]
    data = hub.project_applicability(nodes)['github']
    assert data['invalidCount'] == 20
    assert data['readyCount'] == 0
    assert data['runnableCount'] == 0
    assert len(data['invalidExamples']) == 12
    assert all(item['reason'] for item in data['invalidExamples'])
    assert set(data['invalidExamples'][0]) == {'id', 'type', 'label', 'reason'}


def test_frontend_shows_server_rejection_reasons():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / 'frontend/src/transform_hub.js').read_text()
    assert 'invalidExamples' in js
    assert 'Rejected examples:' in js
    assert '/transforms/hub/applicability' in js
