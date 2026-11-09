"""Offline v0.36.1 regressions: scoped appearance and role, never ownership."""
from __future__ import annotations

from app import blockchain_intelligence as b

BTC = '1BoatSLRHtKNngkdXEeobR76b53LETtpyT'
ETH = '0xde0b295669a9fd93d5f28d9ec85e40f4cb697bae'
OTHER = '0x' + '2' * 40
TXID = 'a' * 64
HASH = '0x' + 'b' * 64
CHECKED = '2026-11-09T00:00:00Z'


def _btc(inputs, outputs):
    row = {'txid': TXID, 'status': {'confirmed': True, 'block_height': 912345},
           'vin': [{'prevout': {'scriptpubkey_address': value}} for value in inputs],
           'vout': [{'scriptpubkey_address': value} for value in outputs], 'fee': 100}
    return b._btc_tx_record(row, BTC, CHECKED)


def _eth(src, dst, failed=False):
    row = {'hash': HASH, 'from': src, 'to': dst, 'value': '1000000000000000000',
           'blockNumber': '22000000', 'timeStamp': '1750000000',
           'isError': '1' if failed else '0', 'txreceipt_status': '0' if failed else '1'}
    return b._eth_record(row, ETH, CHECKED)


def test_btc_input_only_appearance():
    item = _btc([BTC], ['3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy'])
    assert 'appears in transaction inputs;' in item['notes']
    assert item['confidence'] == 'Unverified'
    assert 'ownership' in item['notes']


def test_btc_output_only_appearance():
    item = _btc(['3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy'], [BTC])
    assert 'appears in transaction outputs;' in item['notes']


def test_btc_both_appearances_and_unrelated_rejected():
    assert 'transaction inputs and outputs;' in _btc([BTC], [BTC])['notes']
    assert _btc([], []) is None


def test_eth_sender_and_recipient_roles():
    assert 'Observed address role: sender;' in _eth(ETH, OTHER)['notes']
    assert 'Observed address role: recipient;' in _eth(OTHER, ETH)['notes']
    assert 'Observed address role: both sender and recipient;' in _eth(ETH, ETH)['notes']
    assert _eth(OTHER, '0x' + '3' * 40) is None


def test_eth_failed_transaction_does_not_assert_transfer():
    notes = _eth(ETH, OTHER, failed=True)['notes']
    assert 'execution reported failed' in notes
    assert 'not evidence that value was transferred' in notes
    assert 'reported transaction value' in notes
    assert 'ownership' in notes
