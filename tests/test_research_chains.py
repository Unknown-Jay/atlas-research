"""v0.28.4: bounded DNS -> public IP -> routing/threat chain and reviewed imports."""
from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import research_chains, workflows
from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.setenv('ATLAS_BACKGROUND_MODE', 'embedded')
    workflows.PROVIDER_TIMES.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "v0284.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as cli:
        yield cli
        for task in list(workflows.TASKS.values()):
            task.cancel()
    app.dependency_overrides.clear()
    engine.dispose()


def domain_project(client, domain='example.org'):
    pid = client.post('/api/projects', json={'title': 'Bounded chain'}).json()['id']
    result = client.put(f'/api/projects/{pid}', json={
        'title': 'Bounded chain', 'version': 1,
        'nodes': [{'id': 'd1', 'type': 'Domain', 'label': domain}], 'edges': [], 'history': []})
    assert result.status_code == 200
    return pid


def run_chain(client, pid, *, retries=0):
    response = client.post(f'/api/projects/{pid}/workflows', json={
        'template': 'domain-infrastructure-chain', 'entityIds': ['d1'],
        'maxRetries': retries})
    assert response.status_code == 202, response.text
    rid = response.json()['id']
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        result = client.get(f'/api/projects/{pid}/workflows/{rid}').json()
        if result['status'] not in ('queued', 'running'):
            return rid, result
        time.sleep(.025)
    raise AssertionError(f'Workflow timeout: {result}')


def _finding(kind, label, relation, confidence='Unverified'):
    return {'type': kind, 'label': label, 'relation': relation,
            'sourceUrl': 'https://example.org/evidence', 'citation': 'Simulated public source',
            'notes': 'No attribution established.', 'confidence': confidence}


@pytest.mark.parametrize('value', ['127.0.0.1', '10.1.1.5', '192.168.1.1',
                                    '169.254.100.1', '::1', 'fc00::5', 'not-an-ip'])
def test_excludes_nonpublic_ip(value):
    assert research_chains.public_ip(value) is None


def test_dns_parser_deduplicates_and_filters_private_and_wrong_type():
    response = {'Status': 0, 'Answer': [
        {'type': 1, 'data': '8.8.8.8'}, {'type': 1, 'data': '8.8.8.8'},
        {'type': 1, 'data': '10.0.0.2'}, {'type': 28, 'data': '2001:4860:4860::8888'},
        {'type': 1, 'data': '1.1.1.1'}]}
    result = research_chains.dns_address_findings('example.org', 'A', response)
    assert [r['label'] for r in result] == ['1.1.1.1', '8.8.8.8']
    assert all(r['confidence'] == 'Documented' for r in result)
    assert research_chains.dns_address_findings('example.org', 'A', {'Status': 3}) == []


def test_full_chain_requires_dns_parent_and_preserves_topology(client, monkeypatch):
    called = []

    async def fake(step, subject):
        called.append((step, subject))
        if step == 'dns_a':
            return {'provider': 'Public DNS', 'findings': [
                _finding('IP Address', '8.8.8.8', 'public DNS A record (observed)', 'Documented'),
                _finding('IP Address', '8.8.8.8', 'public DNS A record (observed)', 'Documented'),
                _finding('IP Address', '1.1.1.1', 'public DNS A record (observed)', 'Documented'),
                _finding('IP Address', '9.9.9.9', 'public DNS A record (observed)', 'Documented')]}
        if step == 'dns_aaaa':
            return {'provider': 'Public DNS', 'findings': [
                _finding('IP Address', '2001:4860:4860::8888', 'public DNS AAAA record (observed)', 'Documented')]}
        if step == 'ip_routing':
            return {'provider': 'RIPEstat', 'findings': [
                _finding('Dataset', 'AS15169', 'observed announcing ASN', 'Documented')]}
        if step == 'ip_otx':
            return {'provider': 'AlienVault OTX', 'findings': [
                _finding('Dataset', 'OTX pulse: Sample', 'indicator mentioned in OTX pulse (candidate)')]}
        if step == 'ip_abuseipdb':
            return {'provider': 'AbuseIPDB', 'findings': [
                _finding('Organization', 'Example ISP', 'IP listed with network provider (not attribution)')]}
        raise AssertionError(step)

    monkeypatch.setattr(workflows, 'execute_step', fake)
    pid = domain_project(client)
    rid, record = run_chain(client, pid)
    assert record['status'] == 'awaiting_review'
    assert record['stepCount'] == 8 and record['totalSteps'] == 8
    assert len([c for c in called if c[0] == 'ip_routing']) == 2
    assert ('ip_routing', '9.9.9.9') not in called
    assert all(target in ('8.8.8.8', '1.1.1.1') for step, target in called if step.startswith('ip_'))
    assert len(record['findings']) == 8  # 2 DNS parents + 3 findings for each IP
    assert client.get(f'/api/projects/{pid}').json()['edges'] == []
    children = [i for i, f in enumerate(record['findings']) if f.get('parentKey')]
    selected = children[:1]
    assert client.post(f'/api/projects/{pid}/workflows/{rid}/approve', json={
        'indices': selected, 'projectVersion': 2}).status_code == 422
    assert client.get(f'/api/projects/{pid}').json()['version'] == 2
    ip = record['findings'][selected[0]]['parentKey'][3:]
    parent_index = next(i for i, f in enumerate(record['findings'])
                        if f['type'] == 'IP Address' and f['label'] == ip)
    # Deliberately pass child first: approval must create the DNS parent before its edge.
    approved = client.post(f'/api/projects/{pid}/workflows/{rid}/approve', json={
        'indices': [selected[0], parent_index], 'projectVersion': 2})
    assert approved.status_code == 200, approved.text
    graph = client.get(f'/api/projects/{pid}').json()
    assert len(graph['edges']) == 2
    ip_node = next(n for n in graph['nodes'] if n['type'] == 'IP Address')
    assert graph['edges'][0]['source'] == 'd1' and graph['edges'][0]['target'] == ip_node['id']
    assert graph['edges'][1]['source'] == ip_node['id']
    assert graph['edges'][1]['target'] != 'd1'
    assert graph['edges'][1]['confidence'] in ('Documented', 'Unverified')
    assert graph['version'] == 3


def test_dns_without_public_ip_skips_all_downstream_lookups(client, monkeypatch):
    called = []

    async def fake(step, subject):
        called.append(step)
        return {'provider': step, 'findings': []}

    monkeypatch.setattr(workflows, 'execute_step', fake)
    pid = domain_project(client)
    _, record = run_chain(client, pid)
    assert record['status'] == 'completed'
    assert called == ['dns_a', 'dns_aaaa']
    assert len(record['steps']) == 5
    assert all(s['status'] == 'skipped_no_public_ip' for s in record['steps'][2:])
    assert client.get(f'/api/projects/{pid}').json()['version'] == 2


def test_chain_rejects_bad_input_and_prevents_provider_calls(client, monkeypatch):
    pid = domain_project(client, 'localhost.internal')
    res = client.post(f'/api/projects/{pid}/workflows', json={
        'template': 'domain-infrastructure-chain', 'entityIds': ['d1'], 'maxRetries': 0})
    assert res.status_code == 422
    assert client.get(f'/api/projects/{pid}/workflows').json() == []


def test_executor_rejects_private_ip_before_provider_call(monkeypatch):
    called = []
    async def forbidden(*args, **kwargs):
        called.append(1)
        return {'findings': []}
    monkeypatch.setattr(research_chains.infrastructure_intel, 'inspect', forbidden)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(research_chains.execute('ip_otx', '127.0.0.1'))
    assert exc.value.status_code == 422 and not called
