"""Atlas v0.36.4: read-only, analyst-initiated Bitcoin/Ethereum chain observations.

No keys or wallets are accepted; no POST/broadcast, tracing, ownership attribution,
market-value estimates or direct graph writes. Input comes from
an explicitly labelled saved Dataset node in the Transform Hub.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlsplit
from decimal import Decimal
import hashlib
import os
import re

from fastapi import HTTPException
import httpx

_BTC_API = 'https://blockstream.info/api'
_BTC_PAGE = 'https://blockstream.info'
_ETH_API = 'https://api.etherscan.io/v2/api'
_ETH_PAGE = 'https://etherscan.io'
_MAX_BYTES = 480_000
_LIMIT = 12
_BTC_HASH = re.compile(r'[0-9a-fA-F]{64}\Z')
_ETH_ADDRESS = re.compile(r'0x[a-fA-F0-9]{40}\Z')
_B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
_BECH32_CHARS = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _clean_label(value: object, prefix: str, maximum: int) -> str:
    if (not isinstance(value, str) or value != value.strip() or len(value) > maximum
            or not value.startswith(prefix)):
        raise HTTPException(422, f'Use an exact saved Dataset label beginning {prefix!r}')
    candidate = value[len(prefix):]
    if not candidate or any(ord(c) < 33 or ord(c) > 126 for c in candidate):
        raise HTTPException(422, 'Invalid blockchain identifier')
    return candidate


def _base58_address(address: str) -> bool:
    if not 26 <= len(address) <= 35 or any(c not in _B58 for c in address):
        return False
    n = 0
    for c in address:
        n = n * 58 + _B58.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    raw = b'\0' * (len(address) - len(address.lstrip('1'))) + raw
    if len(raw) != 25 or raw[0] not in (0, 5):
        return False
    return hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4] == raw[21:]


def _bech32_polymod(values: list[int]) -> int:
    checksum = 1
    for v in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1ffffff) << 5) ^ v
        for i, g in enumerate((0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)):
            if (top >> i) & 1:
                checksum ^= g
    return checksum


def _bech32_address(address: str) -> bool:
    if not 14 <= len(address) <= 90 or (address != address.lower() and address != address.upper()):
        return False
    normalized = address.lower()
    if not normalized.startswith('bc1'):
        return False
    data = normalized[3:]
    if len(data) < 7 or any(c not in _BECH32_CHARS for c in data):
        return False
    values = [_BECH32_CHARS.index(c) for c in data]
    version = values[0]
    if version > 16:
        return False
    checksum = _bech32_polymod([3, 3, 0, 2, 3] + values)  # HRP expanded for "bc"
    if checksum != (1 if version == 0 else 0x2bc830a3):
        return False
    payload = values[1:-6]
    bits = 0
    buffer = 0
    program = []
    for v in payload:
        buffer = (buffer << 5) | v
        bits += 5
        while bits >= 8:
            bits -= 8
            program.append((buffer >> bits) & 255)
    if bits >= 5 or (buffer & ((1 << bits) - 1)) or not 2 <= len(program) <= 40:
        return False
    return version != 0 or len(program) in (20, 32)


def btc_address(value: str) -> str:
    address = _clean_label(value, 'BTC ', 110)
    if not (_base58_address(address) or _bech32_address(address)):
        raise HTTPException(422, 'Invalid Bitcoin mainnet address or checksum')
    return address.lower() if address.lower().startswith('bc1') else address


def btc_txid(value: str) -> str:
    txid = _clean_label(value, 'BTC TX ', 74)
    if not _BTC_HASH.fullmatch(txid):
        raise HTTPException(422, 'Expected a 64-character Bitcoin transaction ID')
    return txid.lower()


def eth_address(value: str) -> str:
    addr = _clean_label(value, 'ETH ', 46)
    if not _ETH_ADDRESS.fullmatch(addr):
        raise HTTPException(422, 'Expected a 0x-prefixed 40-hex Ethereum mainnet address')
    # Etherscan lookup is case-insensitive. Mixed-case EIP-55 checksum verification
    # requires Keccak-256; do not pretend an unchecked mixed-case string is validated.
    return addr.lower()


def _secret() -> str:
    value = os.getenv('ATLAS_ETHERSCAN_API_KEY', '').strip()
    if (not 8 <= len(value) <= 160 or value.lower().startswith(('your_', 'example_', 'replace_'))
            or not re.fullmatch(r'[A-Za-z0-9_-]+', value)):
        raise HTTPException(503, 'Configure ATLAS_ETHERSCAN_API_KEY to enable Ethereum research')
    return value


def _uint(value: object, name: str, max_value: int = 10**35) -> int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise HTTPException(502, f'Invalid {name} in provider response')
    text = str(value)
    if not re.fullmatch(r'\d{1,38}', text):
        raise HTTPException(502, f'Invalid {name} in provider response')
    parsed = int(text)
    if parsed > max_value:
        raise HTTPException(502, f'Invalid {name} in provider response')
    return parsed


def _amount(value: int, unit: int, precision: int = 8) -> str:
    return format(Decimal(value) / Decimal(unit), f'.{precision}f').rstrip('0').rstrip('.') or '0'


def _finding(label: str, relation: str, url: str, citation: str, external_id: str, notes: str) -> dict:
    return {'type': 'Dataset', 'label': label[:140], 'relation': relation[:140],
            'sourceUrl': url, 'citation': citation[:550], 'externalId': external_id[:100],
            'notes': notes[:950], 'confidence': 'Unverified'}


def _result(provider: str, subject: str, findings: list[dict], notice: str) -> dict:
    return {'provider': provider, 'subject': subject,
            'status': 'found' if findings else 'no_results', 'findings': findings[:_LIMIT + 1],
            'notice': notice + ' Observations are Unverified; review before graph import.'}


# v0.36.3: explicit, offline preparation for the existing analyst review queue.
# This function does NOT submit, approve, import, or write graph data.
def prepare_review_packet(result: dict, selected_ids: list[str]) -> dict:
    """Return a bounded, validated copy of explicitly selected Dataset findings.

    Selection is by exact externalId, never by a provider-supplied label or implied
    counterparty. Callers must use their existing authenticated review workflow to
    inspect each finding; this function cannot create entities or edges.
    """
    if not isinstance(result, dict) or not isinstance(selected_ids, list) or not 1 <= len(selected_ids) <= _LIMIT:
        raise HTTPException(422, 'Select between 1 and 12 blockchain findings for review')
    if (any(not isinstance(x, str) or len(x) > 100 or not x for x in selected_ids)
            or len(set(selected_ids)) != len(selected_ids)):
        raise HTTPException(422, 'Review selection must contain unique finding IDs')
    provider = result.get('provider')
    if provider not in ('Bitcoin Esplora', 'Etherscan API V2'):
        raise HTTPException(422, 'Unsupported blockchain review provider')
    rows = result.get('findings')
    if not isinstance(rows, list) or len(rows) > _LIMIT + 1:
        raise HTTPException(422, 'Invalid blockchain review findings')
    index = {}
    for row in rows:
        if not isinstance(row, dict):
            raise HTTPException(422, 'Invalid blockchain review finding')
        external_id = row.get('externalId')
        if not isinstance(external_id, str) or external_id in index:
            raise HTTPException(422, 'Duplicate or invalid blockchain finding ID')
        index[external_id] = row
    chosen = []
    for external_id in selected_ids:
        row = index.get(external_id)
        if row is None:
            raise HTTPException(422, 'Selected blockchain finding is not in these results')
        chain = 'bitcoin:1:' if provider == 'Bitcoin Esplora' else 'ethereum:1:'
        if not external_id.startswith(chain) or not re.fullmatch(r'[a-z0-9:]+', external_id):
            raise HTTPException(422, 'Invalid chain-scoped finding ID')
        url = row.get('sourceUrl')
        if not isinstance(url, str) or len(url) > 220:
            raise HTTPException(422, 'Invalid finding provenance URL')
        parsed = urlsplit(url)
        expected_host = 'blockstream.info' if provider == 'Bitcoin Esplora' else 'etherscan.io'
        if (parsed.scheme != 'https' or parsed.netloc != expected_host
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not parsed.path.startswith(('/tx/', '/address/'))):
            raise HTTPException(422, 'Unsupported blockchain provenance URL')
        if row.get('type') != 'Dataset' or row.get('confidence') != 'Unverified':
            raise HTTPException(422, 'Blockchain findings must remain unverified Datasets')
        fields = ('label', 'relation', 'citation', 'notes')
        if any(not isinstance(row.get(k), str) or not row[k] or len(row[k]) > bound
               for k, bound in zip(fields, (140, 140, 550, 950))):
            raise HTTPException(422, 'Invalid blockchain finding fields')
        chosen.append({k: row[k] for k in ('type', 'label', 'relation', 'sourceUrl',
                                            'citation', 'externalId', 'notes', 'confidence')})
    return {'provider': provider, 'subject': result.get('subject') if isinstance(result.get('subject'), str) else '',
            'status': 'awaiting_analyst_review', 'findings': chosen,
            'notice': ('Read-only candidate packet. Review each source and decide whether to import '
                       'with existing authorized analyst controls. Co-appearance and address adjacency '
                       'do not prove ownership, counterparty identity, payment intent, or verified transfer.')}



# v0.36.4: explicit human acknowledgement before a review-only handoff.
# This is a data contract, NOT an authenticated HTTP endpoint or a submission.
def prepare_review_handoff(result: dict, selected_ids: list[str],
                           acknowledged_ids: list[str]) -> dict:
    """Prepare a reproducible, tamper-evident handoff for an analyst review UI.

    Each selected evidence ID must be explicitly acknowledged. The returned
    digest binds the complete sanitized packet, not just the selected IDs.
    It is an integrity fingerprint, NOT a signature or proof of verification.
    """
    packet = prepare_review_packet(result, selected_ids)
    if (not isinstance(acknowledged_ids, list)
            or any(not isinstance(x, str) for x in acknowledged_ids)
            or len(acknowledged_ids) != len(selected_ids)
            or len(set(acknowledged_ids)) != len(acknowledged_ids)
            or set(acknowledged_ids) != set(selected_ids)):
        raise HTTPException(422, 'Every selected blockchain finding requires explicit acknowledgement')
    # No actor identity is accepted or fabricated here. Authentication and
    # authorization belong to the existing workflow that consumes the handoff.
    import json
    canonical = json.dumps(packet, ensure_ascii=True, sort_keys=True,
                           separators=(',', ':'), allow_nan=False).encode('utf-8')
    fingerprint = hashlib.sha256(b'atlas:blockchain-review:v1\x00' + canonical).hexdigest()
    return {
        'schema': 'atlas.blockchain.review-handoff.v1',
        'status': 'requires_authenticated_analyst_review',
        'packet': packet,
        'acknowledgedExternalIds': list(selected_ids),
        'sha256': fingerprint,
        'notice': ('Selection acknowledgement is not approval or verification. '
                   'An authenticated authorized analyst must review and decide '
                   'whether to import candidates using the existing controls. '
                   'No graph changes have been made.'),
    }


async def _get_json(url: str, *, params: dict[str, str] | None = None) -> object:
    """One bounded HTTPS GET to a hard-coded provider endpoint. Never retry or redirect."""
    if not (url.startswith(_BTC_API + '/') or url == _ETH_API):
        raise HTTPException(500, 'Provider endpoint is not permitted')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=5),
                                     follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', url, params=params, headers={'Accept': 'application/json',
                    'User-Agent': 'AtlasResearch/0.36.0 read-only research'}) as response:
                if response.status_code == 429:
                    raise HTTPException(429, 'Blockchain provider rate limit reached')
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Blockchain provider authorization unavailable')
                if response.status_code == 404:
                    return None
                if response.status_code != 200:
                    raise HTTPException(502, f'Blockchain provider returned HTTP {response.status_code}')
                if int(response.headers.get('content-length', '0') or 0) > _MAX_BYTES:
                    raise HTTPException(502, 'Blockchain provider response too large')
                chunks = bytearray()
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > _MAX_BYTES:
                        raise HTTPException(502, 'Blockchain provider response too large')
                try:
                    import json
                    return json.loads(chunks)
                except (ValueError, UnicodeDecodeError) as exc:
                    raise HTTPException(502, 'Invalid blockchain provider JSON') from exc
    except HTTPException:
        raise
    except (httpx.RequestError, ValueError) as exc:
        raise HTTPException(502, 'Blockchain provider request failed') from exc


def _stats(obj: object) -> dict:
    if not isinstance(obj, dict):
        raise HTTPException(502, 'Invalid Bitcoin address statistics')
    return {key: _uint(obj.get(key), key) for key in ('funded_txo_sum', 'spent_txo_sum', 'tx_count')}


def _btc_address_relationships(ins: list, outs: list, observed: str | None = None) -> str:
    """Bounded transaction-side co-appearance, never a payment or owner assertion.

    Public Esplora address fields are untrusted data; only validated mainnet addresses
    are echoed into analyst notes. No cross-input clustering or attribution.
    """
    def addresses(rows: list, input_side: bool) -> list[str]:
        found: set[str] = set()
        for item in rows[:250]:
            if not isinstance(item, dict):
                continue
            output = item.get('prevout') if input_side else item
            if not isinstance(output, dict):
                continue
            addr = output.get('scriptpubkey_address')
            if not isinstance(addr, str) or addr == observed:
                continue
            if _base58_address(addr) or _bech32_address(addr):
                found.add(addr.lower() if addr.lower().startswith('bc1') else addr)
        return sorted(found)

    inputs = addresses(ins, True)
    outputs = addresses(outs, False)
    # Only a small, deterministic excerpt; omit arbitrary provider-supplied strings.
    def sample(items: list[str]) -> str:
        return ', '.join(items[:2]) if items else 'none identified'

    return (f'Observed transaction-side address co-appearances (excluding searched address): '
            f'input side {len(inputs)} distinct, examples {sample(inputs)}; '
            f'output side {len(outputs)} distinct, examples {sample(outputs)}. '
            'Co-appearance is not a verified transfer, counterparty, ownership, or cluster relationship. ')


def _btc_tx_record(row: object, address: str, checked: str) -> dict | None:
    if not isinstance(row, dict) or not isinstance(row.get('txid'), str) or not _BTC_HASH.fullmatch(row['txid']):
        return None
    status = row.get('status')
    if not isinstance(status, dict) or status.get('confirmed') is not True:
        return None
    height = status.get('block_height')
    if height is None:
        return None
    try:
        height = _uint(height, 'Bitcoin block height', 100_000_000)
    except HTTPException:
        return None
    # Esplora transaction history is address-scoped; still check referenced inputs/outputs.
    ins = row.get('vin', [])
    outs = row.get('vout', [])
    if not isinstance(ins, list) or not isinstance(outs, list):
        return None
    addresses = [o.get('scriptpubkey_address') for o in outs if isinstance(o, dict)]
    for inp in ins:
        if isinstance(inp, dict) and isinstance(inp.get('prevout'), dict):
            addresses.append(inp['prevout'].get('scriptpubkey_address'))
    if address not in addresses:
        return None
    # UTXO appearances are not wallet-level direction or counterparty attribution.
    input_seen = any(isinstance(inp, dict) and isinstance(inp.get('prevout'), dict)
                     and inp['prevout'].get('scriptpubkey_address') == address for inp in ins)
    output_seen = any(isinstance(out, dict) and out.get('scriptpubkey_address') == address
                      for out in outs)
    appearance = ('inputs and outputs' if input_seen and output_seen else
                  'inputs' if input_seen else 'outputs')
    txid = row['txid'].lower()
    fee = row.get('fee')
    fee_text = str(_uint(fee, 'Bitcoin fee')) + ' sat' if fee is not None else 'not provided'
    return _finding('BTC confirmed transaction ' + txid[:18] + '…',
                    'appears in Bitcoin address transaction history (not ownership attribution)',
                    f'{_BTC_PAGE}/tx/{txid}', f'Bitcoin mainnet Esplora; block {height}; observed {checked}',
                    'bitcoin:1:tx:' + txid,
                    f'Address {address}; appears in transaction {appearance}; '
                    f'confirmed block height {height}; network fee {fee_text}; '
                    + _btc_address_relationships(ins, outs, address) +
                    'input/output appearance does not establish beneficial ownership, payment intent, '
                    'or a particular counterpart. This is a bounded recent sample.')


async def _bitcoin_details(address: str) -> dict | None:
    details = await _get_json(f'{_BTC_API}/address/{address}')
    if details is not None and (not isinstance(details, dict) or details.get('address') != address):
        raise HTTPException(502, 'Bitcoin provider returned a different address')
    return details


def _confirmed_bitcoin_state(details: dict) -> dict:
    confirmed = _stats(details.get('chain_stats'))
    balance = confirmed['funded_txo_sum'] - confirmed['spent_txo_sum']
    if balance < 0:
        raise HTTPException(502, 'Inconsistent confirmed Bitcoin address statistics')
    return {'confirmedBalanceSats': balance, 'confirmedTransactionCount': confirmed['tx_count']}


async def bitcoin_confirmed_snapshot(value: str) -> tuple[dict, str]:
    address = btc_address(value)
    details = await _bitcoin_details(address)
    if details is None:
        raise HTTPException(502, 'No confirmed Bitcoin address record returned')
    return _confirmed_bitcoin_state(details), f'{_BTC_PAGE}/address/{address}'


async def bitcoin_address(value: str) -> dict:
    address = btc_address(value)
    checked = _utc()
    details = await _bitcoin_details(address)
    if details is None:
        return _result('Bitcoin Esplora', value, [], 'No address record found on Bitcoin mainnet.')
    confirmed = _confirmed_bitcoin_state(details)
    pending = _stats(details.get('mempool_stats'))
    confirmed_sats = confirmed['confirmedBalanceSats']
    # An address balance is the sum of outputs attributed to the *address*, not a wallet balance.
    findings = [_finding('BTC address snapshot ' + address[:20] + '…',
        'has observed Bitcoin address statistics (not a wallet identity)',
        f'{_BTC_PAGE}/address/{address}', f'Bitcoin mainnet Esplora address API; observed {checked}',
        'bitcoin:1:address:' + hashlib.sha256(address.encode()).hexdigest()[:28],
        f'Confirmed address balance {_amount(confirmed_sats, 100_000_000)} BTC ({confirmed_sats} sat); '
        f'confirmed tx count {confirmed["confirmedTransactionCount"]}; mempool tx count {pending["tx_count"]}. '
        'Current address-level state; not a historical balance or ownership claim.')]
    rows = await _get_json(f'{_BTC_API}/address/{address}/txs/chain')
    if not isinstance(rows, list):
        raise HTTPException(502, 'Invalid Bitcoin confirmed transaction page')
    seen = set()
    for row in rows[:25]:
        item = _btc_tx_record(row, address, checked)
        if item and item['externalId'] not in seen:
            seen.add(item['externalId'])
            findings.append(item)
        if len(findings) >= _LIMIT + 1:
            break
    return _result('Bitcoin Esplora', value, findings,
                   'Two public Bitcoin mainnet GETs: address statistics and newest confirmed transaction page. '
                   'Up to 12 confirmed transaction candidates; excludes unconfirmed transactions and pagination.')


async def bitcoin_transaction(value: str) -> dict:
    txid = btc_txid(value)
    checked = _utc()
    row = await _get_json(f'{_BTC_API}/tx/{txid}')
    if row is None:
        return _result('Bitcoin Esplora', value, [], 'No such Bitcoin mainnet transaction found.')
    if not isinstance(row, dict) or str(row.get('txid', '')).lower() != txid:
        raise HTTPException(502, 'Bitcoin provider returned a different transaction')
    status = row.get('status')
    if not isinstance(status, dict) or not isinstance(status.get('confirmed'), bool):
        raise HTTPException(502, 'Bitcoin provider omitted transaction confirmation state')
    height = status.get('block_height') if status['confirmed'] else None
    if height is not None:
        height = _uint(height, 'Bitcoin block height', 100_000_000)
    fee = row.get('fee')
    fee_text = f'{_uint(fee, "Bitcoin transaction fee")} sat' if fee is not None else 'not supplied'
    ins, outs = row.get('vin', []), row.get('vout', [])
    if not isinstance(ins, list) or not isinstance(outs, list):
        raise HTTPException(502, 'Invalid Bitcoin transaction input/output structure')
    item = _finding('BTC transaction ' + txid[:18] + '…',
        'has observed Bitcoin transaction metadata', f'{_BTC_PAGE}/tx/{txid}',
        f'Bitcoin mainnet Esplora; observed {checked}', 'bitcoin:1:tx:' + txid,
        f'Confirmed: {status["confirmed"]}; block height {height if height is not None else "not confirmed"}; '
        f'inputs {len(ins)}; outputs {len(outs)}; network fee {fee_text}. '
        + _btc_address_relationships(ins, outs) +
        'No inference about owners, identities, or beneficiaries.')
    return _result('Bitcoin Esplora', value, [item],
                   'One Bitcoin mainnet transaction metadata request; no raw transaction or broadcast.')


def _eth_envelope(body: object, kind: str) -> object:
    if not isinstance(body, dict):
        raise HTTPException(502, 'Invalid Etherscan API V2 envelope')
    if body.get('status') == '1':
        return body.get('result')
    if kind == 'txlist' and body.get('status') == '0' and body.get('message') == 'No transactions found' and body.get('result') == []:
        return []
    # Do not surface provider errors, which could echo a secret from request parameters.
    raise HTTPException(502, 'Etherscan API V2 rejected the request; check credentials and provider limits')


def _eth_record(row: object, address: str, checked: str) -> dict | None:
    if not isinstance(row, dict):
        return None
    txhash = row.get('hash')
    src, dst = row.get('from'), row.get('to')
    if not isinstance(txhash, str) or not re.fullmatch(r'0x[0-9a-fA-F]{64}', txhash):
        return None
    if not isinstance(src, str) or not isinstance(dst, str) or address not in (src.lower(), dst.lower()):
        return None
    try:
        value = _uint(row.get('value'), 'Ethereum transaction value', 10**38)
        height = _uint(row.get('blockNumber'), 'Ethereum block height', 10**12)
        timestamp = _uint(row.get('timeStamp'), 'Ethereum timestamp', 4_102_444_800)
    except HTTPException:
        return None
    txhash = txhash.lower()
    failed = row.get('isError') == '1' or row.get('txreceipt_status') == '0'
    source_seen = src.lower() == address
    destination_seen = dst.lower() == address
    role = ('both sender and recipient' if source_seen and destination_seen else
            'sender' if source_seen else 'recipient')
    # Address-level transaction adjacency is not identity or successful transfer proof.
    if source_seen and destination_seen:
        adjacency = 'Self-address appearance; no distinct recipient address.'
    elif failed:
        adjacency = 'Observed sender/recipient fields only; execution reported failed, not a completed transfer.'
    else:
        other = dst.lower() if source_seen else src.lower()
        # Strict syntax gate prevents arbitrary provider text entering the relationship note.
        adjacency = (f'Observed external transaction address adjacency to {other}; '
                     'not evidence of a verified value transfer or ownership.') if _ETH_ADDRESS.fullmatch(other) else (
                     'Other endpoint did not pass Ethereum address syntax validation; adjacency omitted.')
    return _finding('ETH transaction ' + txhash[:20] + '…',
        'appears in Ethereum external transaction history (not a known owner)',
        f'{_ETH_PAGE}/tx/{txhash}',
        f'Ethereum mainnet Etherscan V2; block {height}; UNIX timestamp {timestamp}; observed {checked}',
        'ethereum:1:tx:' + txhash,
        f'Observed address role: {role}; from {src.lower()}; to {dst.lower()}; '
        f'reported transaction value {_amount(value, 10**18, 18)} ETH; '
        f'block {height}; execution {"reported failed" if failed else "not reported failed"}. '
        f'{adjacency} '
        'A reported failed execution is not evidence that value was transferred. '
        'External transactions only, not complete token transfers or internal execution traces; '
        'counterparty address does not imply human identity or beneficial ownership.')


async def ethereum_address(value: str) -> dict:
    address = eth_address(value)
    key = _secret()
    checked = _utc()
    base = {'chainid': '1', 'module': 'account', 'address': address, 'apikey': key}
    balance_body = await _get_json(_ETH_API, params={**base, 'action': 'balance', 'tag': 'latest'})
    balance = _uint(_eth_envelope(balance_body, 'balance'), 'Ethereum native balance', 10**38)
    findings = [_finding('ETH address snapshot ' + address[:18] + '…',
        'has observed Ethereum mainnet account balance (not ownership)',
        f'{_ETH_PAGE}/address/{address}', f'Ethereum mainnet Etherscan API V2; observed {checked}',
        'ethereum:1:address:' + address,
        f'Native balance {_amount(balance, 10**18, 18)} ETH ({balance} wei) at provider latest state. '
        'Excludes ERC-20 and ERC-721 balances, staking and other token assets.')]
    tx_body = await _get_json(_ETH_API, params={**base, 'action': 'txlist', 'page': '1',
        'offset': str(_LIMIT), 'sort': 'desc', 'startblock': '0', 'endblock': '99999999'})
    rows = _eth_envelope(tx_body, 'txlist')
    if not isinstance(rows, list):
        raise HTTPException(502, 'Invalid Etherscan external transaction list')
    seen = set()
    for row in rows[:_LIMIT]:
        item = _eth_record(row, address, checked)
        if item and item['externalId'] not in seen:
            seen.add(item['externalId'])
            findings.append(item)
    return _result('Etherscan API V2', value, findings,
                   'Two key-authenticated Ethereum mainnet GETs (balance and first 12 external transactions). '
                   'Not a full transaction history; token and internal transfers are excluded. '
                   'Etherscan provider limits and key terms apply.')
