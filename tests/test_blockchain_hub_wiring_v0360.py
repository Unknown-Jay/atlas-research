"""Production Transform Hub registry and provider review boundary contract."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = {'bitcoin_address_snapshot', 'bitcoin_transaction_detail', 'ethereum_address_snapshot'}


def test_blockchain_module_only_passive_network_requests():
    source = (ROOT / 'app' / 'blockchain_intelligence.py').read_text()
    assert '_BTC_API = ' in source and '_ETH_API = ' in source
    assert 'follow_redirects=False' in source
    assert 'trust_env=False' in source


def test_transform_hub_registers_three_review_only_adapters():
    hub = (ROOT / 'app' / 'transform_hub.py').read_text(encoding='utf-8')
    tree = ast.parse(hub)
    ids = set()
    for statement in tree.body:
        if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
            continue
        call = statement.value
        if not isinstance(call.func, ast.Name) or call.func.id != '_built_in' or not call.args:
            continue
        manifest = call.args[0]
        if isinstance(manifest, ast.Call) and manifest.args and isinstance(manifest.args[0], ast.Constant):
            ids.add(manifest.args[0].value)
    assert IDS.issubset(ids)
    assert hub.count('from . import blockchain_intelligence') == 1
    assert hub.count("'bitcoin_address_snapshot'") == 1
    assert hub.count("'bitcoin_transaction_detail'") == 1
    assert hub.count("'ethereum_address_snapshot'") == 1
    assert "secrets=('ATLAS_ETHERSCAN_API_KEY',)" in hub
    assert "('Dataset',), ('Dataset',)" in hub
    # All execution still uses existing central Transform Hub authorization and review.
    assert 'provider_usage.reserve' in hub
