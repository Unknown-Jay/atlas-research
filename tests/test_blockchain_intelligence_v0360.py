"""Offline security, provenance and interpretation regressions for v0.36.0."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from app import blockchain_intelligence as b
from app.version import VERSION

BTC = '1BoatSLRHtKNngkdXEeobR76b53LETtpyT'
BTC_P2SH = '3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy'
ETH = '0xde0b295669a9fd93d5f28d9ec85e40f4cb697bae'
TX = 'a' * 64
ETX = '0x' + 'b' * 64


def fake_network(monkeypatch, handler):
    real_client = httpx.AsyncClient
    def client(*args, **kwargs):
        assert kwargs['trust_env'] is False
        assert kwargs['follow_redirects'] is False
        assert kwargs['timeout'].connect <= 5
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)
    monkeypatch.setattr(b.httpx, 'AsyncClient', client)


def sample_btc_tx(txid=TX):
    return {'txid': txid, 'status': {'confirmed': True, 'block_height': 912345},
            'vin': [{'prevout': {'scriptpubkey_address': BTC}}],
            'vout': [{'scriptpubkey_address': BTC_P2SH}], 'fee': 311}


def sample_eth_tx(hash=ETX, from_addr=ETH):
    return {'hash': hash, 'from': from_addr, 'to': '0x' + '2'*40, 'blockNumber': '22000000',
            'timeStamp': '1750000000', 'value': '1000000000000000000',
            'isError': '0', 'txreceipt_status': '1'}


def assert_unverified(items, provider, chain):
    assert items['provider'] == provider
    assert len(items['findings']) >= 1
    for row in items['findings']:
        assert row['confidence'] == 'Unverified'
        assert row['type'] == 'Dataset'
        assert row['sourceUrl'].startswith('https://')
        assert chain in row['externalId']
        assert row['citation']
        assert row['notes']


def test_version_is_at_least_0360():
    assert tuple(int(x) for x in VERSION.split('.')) >= (0, 36, 0)


@pytest.mark.parametrize('address', [BTC, BTC_P2SH])
def test_base58_checksum_valid(address):
    assert b.btc_address('BTC ' + address) == address


@pytest.mark.parametrize('bad', [
    '', 'BTC ', 'btc ' + BTC, 'BTC  ' + BTC, 'BTC ' + BTC + ' ',
    'BTC ' + BTC[:-1] + 'U', 'BTC ' + BTC + '!',
    'BTC tb1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh',
    'BTC 10.0.0.1', 'BTC https://blockstream.info/api',
    'BTC ' + '1'*50, 'ETH ' + ETH,
])
def test_btc_invalid_rejected(bad):
    with pytest.raises(HTTPException) as exc:
        b.btc_address(bad)
    assert exc.value.status_code == 422


def test_bech32_valid_and_case():
    # Valid mainnet Bech32 v0 address with mixed-case prevention.
    addr = 'BC1QXY2KGDYGJRSQTZQ2N0YRF2493P83KKFJHX0WLH'
    assert b.btc_address('BTC ' + addr) == addr.lower()


@pytest.mark.parametrize('bad', [
    'BTC TX abc', 'BTC TX ' + 'g'*64, 'BTC TX 0x' + TX,
    'BTC TX ' + TX + ' ', 'BTC ' + TX, 'BTC TX ' + 'a'*63,
])
def test_txid_invalid_rejected(bad):
    with pytest.raises(HTTPException) as e:
        b.btc_txid(bad)
    assert e.value.status_code == 422


def test_txid_lowercasing():
    assert b.btc_txid('BTC TX ' + 'A'*64) == 'a'*64


@pytest.mark.parametrize('bad', [
    ETH, 'eth ' + ETH, 'ETH ' + ETH + ' ', 'ETH  ' + ETH,
    'ETH 0x' + 'a'*39, 'ETH ' + '1'*40, 'ETH https://etherscan.io',
    'ETH 0x' + 'g'*40, 'BTC ' + BTC,
])
def test_eth_address_invalid(bad):
    with pytest.raises(HTTPException) as e:
        b.eth_address(bad)
    assert e.value.status_code == 422


def test_eth_address_lowercase():
    assert b.eth_address('ETH ' + ETH.upper().replace('0X', '0x')) == ETH


@pytest.mark.parametrize('key', ['', 'your_key', 'replace_here', 'abc', 'BAD KEY', 'a'*161])
def test_secret_rejects_unconfigured(monkeypatch, key):
    monkeypatch.setenv('ATLAS_ETHERSCAN_API_KEY', key)
    with pytest.raises(HTTPException) as e:
        b._secret()
    assert e.value.status_code == 503


def test_secret_valid(monkeypatch):
    monkeypatch.setenv('ATLAS_ETHERSCAN_API_KEY', 'abcde12345678')
    assert b._secret() == 'abcde12345678'


@pytest.mark.parametrize('value', [True, -1, '-5', '1.5', 2.2, 'x', None, 10**40])
def test_invalid_provider_integer(value):
    with pytest.raises(HTTPException) as e:
        b._uint(value, 'test')
    assert e.value.status_code == 502


def test_format_is_exact_decimal():
    assert b._amount(10**18 + 1, 10**18, 18) == '1.000000000000000001'
    assert b._amount(200_000_000, 100_000_000) == '2'


@pytest.mark.asyncio
async def test_btc_address_snapshot_two_fixed_gets(monkeypatch):
    urls = []
    def handler(req):
        assert req.method == 'GET'
        assert req.url.host == 'blockstream.info'
        urls.append(str(req.url))
        if req.url.path.endswith('/txs/chain'):
            return httpx.Response(200, json=[sample_btc_tx(), sample_btc_tx(),
                sample_btc_tx('c'*64), {'txid': 'd'*64, 'status': {'confirmed': False}},
                {'txid': 'e'*64, 'status': {'confirmed': True, 'block_height': 42}, 'vin': [], 'vout': []}])
        return httpx.Response(200, json={'address': BTC,
             'chain_stats': {'funded_txo_sum': 205_000_000, 'spent_txo_sum': 5_000_000, 'tx_count': 3},
             'mempool_stats': {'funded_txo_sum': 0, 'spent_txo_sum': 0, 'tx_count': 1}})
    fake_network(monkeypatch, handler)
    result = await b.bitcoin_address('BTC ' + BTC)
    assert len(urls) == 2
    assert urls[0].endswith('/address/' + BTC)
    assert urls[1].endswith('/address/' + BTC + '/txs/chain')
    assert len(result['findings']) == 3  # snapshot + de-duplicated txs
    assert '2 BTC' in result['findings'][0]['notes']
    assert 'confirmed tx count 3' in result['findings'][0]['notes']
    assert_unverified(result, 'Bitcoin Esplora', 'bitcoin:1:')
    assert 'not a known owner' not in result['findings'][0]['notes']


@pytest.mark.asyncio
async def test_btc_missing_address_no_second_request(monkeypatch):
    requests = []
    def handler(req):
        requests.append(req)
        return httpx.Response(404)
    fake_network(monkeypatch, handler)
    got = await b.bitcoin_address('BTC ' + BTC)
    assert got['status'] == 'no_results'
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_btc_wrong_address_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, json={'address': BTC_P2SH}))
    with pytest.raises(HTTPException) as exc:
        await b.bitcoin_address('BTC ' + BTC)
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_btc_negative_balance_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, json={'address': BTC,
             'chain_stats': {'funded_txo_sum': 0, 'spent_txo_sum': 1, 'tx_count': 1},
             'mempool_stats': {'funded_txo_sum': 0, 'spent_txo_sum': 0, 'tx_count': 0}}))
    with pytest.raises(HTTPException):
        await b.bitcoin_address('BTC ' + BTC)


@pytest.mark.asyncio
async def test_btc_transaction_detail(monkeypatch):
    seen = []
    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, json=sample_btc_tx())
    fake_network(monkeypatch, handler)
    result = await b.bitcoin_transaction('BTC TX ' + TX)
    assert seen == ['https://blockstream.info/api/tx/' + TX]
    assert len(result['findings']) == 1
    assert 'network fee 311 sat' in result['findings'][0]['notes']
    assert_unverified(result, 'Bitcoin Esplora', 'bitcoin:1:')


@pytest.mark.asyncio
async def test_btc_transaction_unconfirmed(monkeypatch):
    tx = sample_btc_tx()
    tx['status'] = {'confirmed': False}
    fake_network(monkeypatch, lambda req: httpx.Response(200, json=tx))
    result = await b.bitcoin_transaction('BTC TX ' + TX)
    assert 'not confirmed' in result['findings'][0]['notes']


@pytest.mark.asyncio
async def test_btc_tx_wrong_hash_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, json=sample_btc_tx('b'*64)))
    with pytest.raises(HTTPException) as e:
        await b.bitcoin_transaction('BTC TX ' + TX)
    assert e.value.status_code == 502


@pytest.mark.asyncio
async def test_eth_two_gets_native_only(monkeypatch):
    monkeypatch.setenv('ATLAS_ETHERSCAN_API_KEY', 'examplevalue123')
    calls = []
    def handler(req):
        calls.append(req)
        assert req.method == 'GET'
        assert req.url.host == 'api.etherscan.io'
        assert req.url.path == '/v2/api'
        assert req.url.params['chainid'] == '1'
        assert req.url.params['apikey'] == 'examplevalue123'
        assert req.url.params['module'] == 'account'
        if req.url.params['action'] == 'balance':
            assert req.url.params['tag'] == 'latest'
            return httpx.Response(200, json={'status': '1', 'message': 'OK', 'result': str(2*10**18 + 1)})
        assert req.url.params['action'] == 'txlist'
        assert req.url.params['offset'] == '12'
        assert req.url.params['page'] == '1'
        return httpx.Response(200, json={'status': '1', 'message': 'OK', 'result': [
            sample_eth_tx(), sample_eth_tx(), sample_eth_tx('0x'+'c'*64),
            sample_eth_tx('0x'+'d'*64, '0x' + 'f'*40)]})
    fake_network(monkeypatch, handler)
    got = await b.ethereum_address('ETH ' + ETH)
    assert len(calls) == 2
    assert len(got['findings']) == 3  # snapshot, unique scoped external txs
    assert '2.000000000000000001 ETH' in got['findings'][0]['notes']
    assert_unverified(got, 'Etherscan API V2', 'ethereum:1:')
    assert 'token' in got['notice'].lower()
    assert 'examplevalue123' not in str(got)


@pytest.mark.asyncio
async def test_eth_zero_transactions_envelope(monkeypatch):
    monkeypatch.setenv('ATLAS_ETHERSCAN_API_KEY', 'ab12345678')
    def handler(req):
        if req.url.params['action'] == 'balance':
            return httpx.Response(200, json={'status': '1', 'message': 'OK', 'result': '0'})
        return httpx.Response(200, json={'status': '0', 'message': 'No transactions found', 'result': []})
    fake_network(monkeypatch, handler)
    got = await b.ethereum_address('ETH ' + ETH)
    assert len(got['findings']) == 1
    assert got['findings'][0]['notes'].startswith('Native balance 0 ETH')


@pytest.mark.asyncio
async def test_eth_invalid_envelope_ignores_provider_message(monkeypatch):
    monkeypatch.setenv('ATLAS_ETHERSCAN_API_KEY', 'ab12345678')
    fake_network(monkeypatch, lambda req: httpx.Response(200, json={'status': '0',
        'message': 'Invalid API Key ab12345678', 'result': 'Error!'}))
    with pytest.raises(HTTPException) as exc:
        await b.ethereum_address('ETH ' + ETH)
    assert exc.value.status_code == 502
    assert 'ab12345678' not in str(exc.value.detail)


@pytest.mark.asyncio
async def test_eth_key_gate_precedes_network(monkeypatch):
    monkeypatch.delenv('ATLAS_ETHERSCAN_API_KEY', raising=False)
    fake_network(monkeypatch, lambda req: pytest.fail('No network without key'))
    with pytest.raises(HTTPException) as exc:
        await b.ethereum_address('ETH ' + ETH)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize('status,expected', [(429, 429), (401, 503), (403, 503), (500, 502), (301, 502)])
async def test_provider_status_mapping(monkeypatch, status, expected):
    fake_network(monkeypatch, lambda req: httpx.Response(status, headers={'Location': 'https://attacker.invalid/'}))
    with pytest.raises(HTTPException) as exc:
        await b.bitcoin_transaction('BTC TX ' + TX)
    assert exc.value.status_code == expected


@pytest.mark.asyncio
async def test_provider_oversize_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, content=b' ' * (b._MAX_BYTES + 1)))
    with pytest.raises(HTTPException) as exc:
        await b.bitcoin_transaction('BTC TX ' + TX)
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_provider_bad_json_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, content=b'{'))
    with pytest.raises(HTTPException) as exc:
        await b.bitcoin_transaction('BTC TX ' + TX)
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_invalid_json_structure_rejected(monkeypatch):
    fake_network(monkeypatch, lambda req: httpx.Response(200, json=['a']))
    with pytest.raises(HTTPException) as exc:
        await b.bitcoin_transaction('BTC TX ' + TX)
    assert exc.value.status_code == 502


def test_only_get_read_only_and_no_graph_writes():
    source = (Path(__file__).resolve().parents[1] / 'app/blockchain_intelligence.py').read_text()
    assert "client.stream('GET'" in source
    for forbidden in ('db.commit(', '.post(', 'eth_sendTransaction', 'sendrawtransaction', 'private_key', 'mnemonic', 'seed_phrase'):
        assert forbidden not in source
