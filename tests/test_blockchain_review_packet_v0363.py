"""Offline v0.36.3 explicit analyst review packet contract."""
from copy import deepcopy
import pytest
from fastapi import HTTPException
from app import blockchain_intelligence as b
from app.version import VERSION

BTC = '1BoatSLRHtKNngkdXEeobR76b53LETtpyT'
ETH = '0xde0b295669a9fd93d5f28d9ec85e40f4cb697bae'
CHECKED = '2026-11-09T00:00:00Z'


def bitcoin_result():
    txid = 'a' * 64
    row = {'txid': txid, 'status': {'confirmed': True, 'block_height': 912345},
           'vin': [{'prevout': {'scriptpubkey_address': BTC}}],
           'vout': [{'scriptpubkey_address': BTC}], 'fee': 23}
    return {'provider': 'Bitcoin Esplora', 'subject': 'BTC ' + BTC,
            'findings': [b._btc_tx_record(row, BTC, CHECKED)]}


def ethereum_result():
    row = {'hash': '0x' + 'b' * 64, 'from': ETH, 'to': '0x' + '2'*40,
           'value': '1', 'blockNumber': '22000000', 'timeStamp': '1750000000',
           'isError': '0', 'txreceipt_status': '1'}
    return {'provider': 'Etherscan API V2', 'subject': 'ETH ' + ETH,
            'findings': [b._eth_record(row, ETH, CHECKED)]}


def test_version():
    assert tuple(map(int, VERSION.split('.'))) >= (0, 36, 3)


@pytest.mark.parametrize('factory', [bitcoin_result, ethereum_result])
def test_explicit_selection_preserves_evidence_and_does_not_mutate(factory):
    source = factory()
    before = deepcopy(source)
    id_ = source['findings'][0]['externalId']
    packet = b.prepare_review_packet(source, [id_])
    assert source == before
    assert packet['status'] == 'awaiting_analyst_review'
    assert packet['findings'] == source['findings']
    assert packet['findings'][0] is not source['findings'][0]
    assert packet['findings'][0]['confidence'] == 'Unverified'
    assert 'authorized analyst controls' in packet['notice']


@pytest.mark.parametrize('chosen', [[], ['missing'], ['a'] * 13, ['x','x'], 'not-a-list'])
def test_invalid_selections_fail_closed(chosen):
    with pytest.raises(HTTPException) as exc:
        b.prepare_review_packet(bitcoin_result(), chosen)
    assert exc.value.status_code == 422


def test_provider_mismatch_and_missing_provenance_fail_closed():
    source = bitcoin_result()
    external_id = source['findings'][0]['externalId']
    for mutation in (
        lambda x: x.update(provider='Etherscan API V2'),
        lambda x: x['findings'][0].update(sourceUrl='https://blockstream.info.evil.com/tx/abc'),
        lambda x: x['findings'][0].update(sourceUrl='https://blockstream.info/tx/abc?apikey=secret'),
        lambda x: x['findings'][0].update(confidence='Verified'),
        lambda x: x['findings'][0].update(type='Person'),
        lambda x: x['findings'][0].update(externalId='ethereum:1:tx:abc'),
    ):
        modified = deepcopy(source)
        mutation(modified)
        with pytest.raises(HTTPException) as exc:
            b.prepare_review_packet(modified, [external_id])
        assert exc.value.status_code == 422


def test_duplicate_provider_rows_rejected():
    source = bitcoin_result()
    source['findings'].append(deepcopy(source['findings'][0]))
    with pytest.raises(HTTPException):
        b.prepare_review_packet(source, [source['findings'][0]['externalId']])


def test_extraneous_provider_fields_are_not_exported():
    source = ethereum_result()
    source['findings'][0]['walletSecret'] = 'never-export'
    id_ = source['findings'][0]['externalId']
    assert 'walletSecret' not in b.prepare_review_packet(source, [id_])['findings'][0]
