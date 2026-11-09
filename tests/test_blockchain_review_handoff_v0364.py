"""v0.36.4: read-only analyst-acknowledged blockchain review handoff."""
from copy import deepcopy
import pytest
from fastapi import HTTPException

from app import blockchain_intelligence as b
from app.version import VERSION
from test_blockchain_review_packet_v0363 import bitcoin_result, ethereum_result


def test_version_at_least_0364():
    assert tuple(map(int, VERSION.split('.'))) >= (0, 36, 4)


@pytest.mark.parametrize('factory', [bitcoin_result, ethereum_result])
def test_acknowledged_handoff_is_deterministic_and_non_mutating(factory):
    source = factory()
    before = deepcopy(source)
    finding_id = source['findings'][0]['externalId']
    one = b.prepare_review_handoff(source, [finding_id], [finding_id])
    two = b.prepare_review_handoff(source, [finding_id], [finding_id])
    assert one == two
    assert source == before
    assert one['schema'] == 'atlas.blockchain.review-handoff.v1'
    assert one['status'] == 'requires_authenticated_analyst_review'
    assert one['packet']['status'] == 'awaiting_analyst_review'
    assert one['packet']['findings'][0]['confidence'] == 'Unverified'
    assert len(one['sha256']) == 64
    assert 'No graph changes' in one['notice']


@pytest.mark.parametrize('acks', [[], ['other'], ['x', 'x'], 'not-a-list', [9], [None]])
def test_incomplete_or_invalid_acknowledgement_is_rejected(acks):
    source = bitcoin_result()
    item_id = source['findings'][0]['externalId']
    with pytest.raises(HTTPException) as exc:
        b.prepare_review_handoff(source, [item_id], acks)
    assert exc.value.status_code == 422


def test_acknowledgement_does_not_weaken_packet_validation():
    source = bitcoin_result()
    item_id = source['findings'][0]['externalId']
    source['findings'][0]['confidence'] = 'Verified'
    with pytest.raises(HTTPException) as exc:
        b.prepare_review_handoff(source, [item_id], [item_id])
    assert exc.value.status_code == 422


def test_provenance_change_changes_fingerprint():
    source = bitcoin_result()
    item_id = source['findings'][0]['externalId']
    first = b.prepare_review_handoff(source, [item_id], [item_id])
    source['findings'][0]['notes'] += ' Additional analyst-visible context.'
    second = b.prepare_review_handoff(source, [item_id], [item_id])
    assert first['sha256'] != second['sha256']


def test_extra_untrusted_fields_do_not_leave_sanitized_packet():
    source = ethereum_result()
    item_id = source['findings'][0]['externalId']
    source['findings'][0]['secret'] = 'not-for-export'
    handoff = b.prepare_review_handoff(source, [item_id], [item_id])
    assert 'secret' not in handoff['packet']['findings'][0]
