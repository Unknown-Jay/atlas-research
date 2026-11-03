"""Contact Intelligence regression tests; no live DNS or private account lookups."""
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import contact_intel
from app.main import app
from app.database import Base, get_db
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.mark.asyncio
async def test_email_extracts_domain_and_deduplicates_public_mx(monkeypatch):
    async def fake_dns(domain, record):
        assert domain == 'example.org' and record == 'MX'
        return {'Status': 0, 'Answer': [
            {'type': 15, 'data': '10 mail.example.org.'},
            {'type': 15, 'data': '20 mail.example.org.'},
            {'type': 1, 'data': '192.0.2.1'},
            {'type': 15, 'data': '0 bad.local.'},
        ]}
    monkeypatch.setattr(contact_intel.providers, 'dns_lookup', fake_dns)
    out = await contact_intel.inspect_email('Research@EXAMPLE.ORG')
    assert out['metadata']['domain'] == 'example.org'
    assert out['metadata']['mailboxVerified'] is False
    assert out['metadata']['mxStatus'] == 'records_found'
    assert [(f['relation'], f['label']) for f in out['findings']] == [
        ('email domain', 'example.org'), ('domain MX server', 'mail.example.org')]
    assert 'No SMTP probe' in out['notice']


@pytest.mark.asyncio
async def test_email_dns_failure_is_not_negative_result(monkeypatch):
    async def offline(*_):
        raise RuntimeError('upstream unavailable')
    monkeypatch.setattr(contact_intel.providers, 'dns_lookup', offline)
    out = await contact_intel.inspect_email('test@example.org')
    assert out['metadata']['mxStatus'] == 'unavailable'
    assert len(out['findings']) == 1
    assert out['metadata']['mailboxVerified'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', ['x', 'no-at', 'x@@example.org', '.x@example.org', 'x@localhost',
                                      'x@127.0.0.1', 'x@domain.internal'])
async def test_email_rejects_invalid_or_local_names(bad):
    with pytest.raises(HTTPException) as e:
        await contact_intel.inspect_email(bad)
    assert e.value.status_code == 422


def test_phone_metadata_only(monkeypatch):
    # Stub the official library at its integration boundary; the actual
    # Docker build installs the pinned libphonenumber metadata package.
    class FakeError(Exception):
        pass
    pn=SimpleNamespace(
        NumberParseException=FakeError,
        parse=lambda value,region: SimpleNamespace(country_code=358,region='FI'),
        is_possible_number=lambda value:True,
        is_valid_number=lambda value:True,
        region_code_for_number=lambda value:'FI',
        number_type=lambda value:1,
        format_number=lambda value,style:'+358401234567',
        PhoneNumberFormat=SimpleNamespace(E164=1),
        PhoneNumberType=SimpleNamespace(MOBILE=1,FIXED_LINE=2,FIXED_LINE_OR_MOBILE=3,
                TOLL_FREE=4,PREMIUM_RATE=5,VOIP=6))
    monkeypatch.setitem(sys.modules, 'phonenumbers', pn)
    out=contact_intel.inspect_phone('+358 40 123 4567')
    assert out['metadata']['e164']=='+358401234567'
    assert out['metadata']['ownerKnown'] is False
    assert out['metadata']['activeServiceKnown'] is False
    assert out['findings'][0]['type']=='Place'
    assert 'does not show where' in out['findings'][0]['notes']


def test_phone_rejects_unparseable_numbers_without_network():
    for bad in ['hello', '123', '+123<script>', 'tel:+358400000000', '0'*45]:
        with pytest.raises(HTTPException) as error:
            contact_intel.inspect_phone(bad)
        assert error.value.status_code == 422


def test_api_is_authenticated_and_can_store_phone_entities(tmp_path,monkeypatch):
    token='contact-intel-long-private-test-token-12345'
    monkeypatch.setenv('ATLAS_API_TOKEN',token)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN','1')
    engine=create_engine(f"sqlite:///{tmp_path/'contact.db'}", connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    session=sessionmaker(bind=engine,expire_on_commit=False)
    def override():
        with session() as db:yield db
    app.dependency_overrides[get_db]=override
    with TestClient(app) as client:
        assert client.post('/api/transforms/contact/email',json={'email':'foo@example.org'}).status_code==401
        auth={'Authorization':'Bearer '+token}
        monkeypatch.setattr('app.main.inspect_phone',lambda number,region=None: {'provider':'Phone Intelligence','findings':[]})
        result=client.post('/api/transforms/contact/phone',json={'number':'+358401234567'},headers=auth)
        assert result.status_code==200
        pid=client.post('/api/projects',json={'title':'Contact Test'},headers=auth).json()['id']
        graph={'version':1,'title':'Contact Test','isDemo':False,'nodes':[{'id':'a','type':'Phone','label':'+358401234567'},
          {'id':'b','type':'Place','label':'FI numbering region'}],
          'edges':[{'id':'e','source':'a','target':'b','label':'numbering plan region','confidence':'Documented',
             'citation':'libphonenumber metadata','notes':'Not subscriber location','provider':'Phone Intelligence'}], 'history':[]}
        assert client.put('/api/projects/'+pid,json=graph,headers=auth).status_code==200
        recovered=client.get('/api/projects/'+pid,headers=auth).json()
        assert recovered['nodes'][0]['type']=='Phone'
        assert recovered['edges'][0]['provider']=='Phone Intelligence'
    app.dependency_overrides.clear()
    engine.dispose()


def test_reproducible_frontend_contains_contact_controls():
    root=Path(__file__).resolve().parents[1]
    build=(root/'make_frontend.py').read_text()
    assert build.index('frontend_phase10_blacksite_patch.py') < build.index('frontend_phase11_contact_patch.py')
    html=(root/'app/static/index.html').read_text()
    for phrase in ['Contact Intelligence','contact phone','contact email',"const TYPES={Phone:",'atlasContactForm']:
        assert phrase in html
