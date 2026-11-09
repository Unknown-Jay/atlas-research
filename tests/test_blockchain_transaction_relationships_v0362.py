"""Offline, backward-compatible v0.36.2 transaction relationship regressions."""
from __future__ import annotations

from app import blockchain_intelligence as b
from app.version import VERSION

BTC = '1BoatSLRHtKNngkdXEeobR76b53LETtpyT'
OTHER = '3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy'
ETH = '0xde0b295669a9fd93d5f28d9ec85e40f4cb697bae'
SECOND = '0x' + '2' * 40
CHECKED = '2026-11-09T00:00:00Z'


def btc_row():
    return {'txid': 'a'*64, 'status': {'confirmed': True, 'block_height': 912345},
            'vin': [{'prevout': {'scriptpubkey_address': BTC}},
                    {'prevout': {'scriptpubkey_address': OTHER}}],
            'vout': [{'scriptpubkey_address': OTHER}], 'fee': 25}


def eth_row(src=ETH, dst=SECOND, failed=False):
    return {'hash': '0x' + 'b'*64, 'from': src, 'to': dst,
            'value': '1000000000000000000', 'blockNumber': '22000000',
            'timeStamp': '1750000000', 'isError': '1' if failed else '0',
            'txreceipt_status': '0' if failed else '1'}


def test_version():
    assert tuple(map(int, VERSION.split('.'))) >= (0, 36, 2)


def test_bitcoin_confirmed_relationship_notes_are_review_only():
    finding = b._btc_tx_record(btc_row(), BTC, CHECKED)
    assert finding['confidence'] == 'Unverified'
    assert finding['type'] == 'Dataset'
    assert 'input side 1 distinct' in finding['notes']
    assert 'output side 1 distinct' in finding['notes']
    assert OTHER in finding['notes']
    assert 'not a verified transfer' in finding['notes']
    assert finding['externalId'] == 'bitcoin:1:tx:' + 'a'*64


def test_bitcoin_does_not_echo_untrusted_provider_addresses():
    data = btc_row()
    data['vout'].append({'scriptpubkey_address': '<script>alert(1)</script>'})
    summary = b._btc_address_relationships(data['vin'], data['vout'], BTC)
    assert '<script>' not in summary
    assert 'output side 1 distinct' in summary


def test_bitcoin_context_is_bounded_deterministic_and_not_clustered():
    data = btc_row()
    data['vin'] *= 400
    data['vout'] *= 400
    text = b._btc_address_relationships(data['vin'], data['vout'], BTC)
    assert text.count(OTHER) == 2
    assert 'cluster relationship' in text
    assert len(text) < 500


def test_ethereum_successful_adjacency_is_not_transfer_proof():
    finding = b._eth_record(eth_row(), ETH, CHECKED)
    assert finding['confidence'] == 'Unverified'
    assert 'address adjacency to ' + SECOND in finding['notes']
    assert 'not evidence of a verified value transfer' in finding['notes']


def test_ethereum_failed_execution_not_completed_transfer():
    notes = b._eth_record(eth_row(failed=True), ETH, CHECKED)['notes']
    assert 'execution reported failed' in notes
    assert 'not a completed transfer' in notes
    assert 'address adjacency to' not in notes


def test_ethereum_self_address_has_no_distinct_partner():
    notes = b._eth_record(eth_row(src=ETH, dst=ETH), ETH, CHECKED)['notes']
    assert 'Self-address appearance; no distinct recipient address' in notes


def test_ethereum_invalid_other_endpoint_is_not_echoed_as_adjacency():
    notes = b._eth_record(eth_row(dst='not-an-address'), ETH, CHECKED)['notes']
    assert 'adjacency omitted' in notes
    assert 'address adjacency to not-an-address' not in notes
