import pytest
from fastapi import HTTPException
from app import providers


@pytest.mark.asyncio
async def test_wikidata_reviewed_findings(monkeypatch):
    async def fake_fetch(url, *, params=None, cache_key=None):
        if params["action"] == "wbsearchentities":
            return {"search": [{"id": "Q123", "label": "Example University", "description": "Institution"},
                               {"id": "NOT-Q", "label": "Ignored"}]}
        if params["ids"] == "Q123":
            return {"entities": {"Q123": {"claims": {
                "P159": [{"id": "Q123$ABC", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q456"}}}}],
                "P856": [{"id": "Q123$DEF", "mainsnak": {"snaktype": "value", "datavalue": {"value": "https://example.org"}}}],
                "P127": [{"rank": "deprecated", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q999"}}}}]}}}}
        return {"entities": {"Q456": {"labels": {"en": {"value": "Helsinki"}}}}}
    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    results = await providers.wikidata_search("Example University")
    assert len(results["matches"]) == 1
    detail = await providers.wikidata_entity("Q123")
    assert len(detail["findings"]) == 2
    assert detail["findings"][0]["externalId"] == "Q456"
    assert detail["findings"][0]["label"] == "Helsinki"
    assert "Q123$ABC" in detail["findings"][0]["citation"]
    assert detail["findings"][1]["type"] == "Website"
    assert "review" in detail["notice"].lower()


@pytest.mark.asyncio
async def test_rdap_nameserver_registrar_and_privacy(monkeypatch):
    async def fake_fetch(url, *, params=None, cache_key=None):
        if "iana.org" in url:
            return {"services": [[ ["org"], ["https://rdap.example-registry.org/rdap/"] ]]}
        assert url == "https://rdap.example-registry.org/rdap/domain/example.org"
        return {"nameservers": [{"ldhName": "NS1.EXAMPLE.ORG"}],
                "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Test Registrar"]]],
                              "email": "private@example.org"}, {"roles": ["registrant"], "handle": "PRIVATE PERSON"}]}
    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    results = await providers.rdap("example.org")
    assert [(r["relation"], r["label"]) for r in results["findings"]] == [
        ("RDAP nameserver", "ns1.example.org"), ("domain registrar", "Test Registrar")]
    assert "PRIVATE PERSON" not in str(results)
    assert "private@example.org" not in str(results)


@pytest.mark.asyncio
async def test_ct_filters_outside_domain_and_duplicates(monkeypatch):
    async def fake_fetch(url, *, params=None, cache_key=None):
        assert params["q"] == "%.example.org"
        return [{"id": 10, "name_value": "one.example.org\n*.two.example.org\nnotexample.org\nexample.org"},
                {"id": 20, "name_value": "one.example.org\nthree.example.org"}]
    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    out = await providers.certificate_transparency("example.org")
    assert [r["label"] for r in out["findings"]] == ["one.example.org", "two.example.org", "three.example.org"]
    assert all("ownership" in r["notes"] for r in out["findings"])


def test_input_validation_and_url_safety():
    for name in ["http://localhost", "localhost", "a.local", "127.0.0.1", "a..b.org", "a.example", "-bad.org"]:
        with pytest.raises(HTTPException):
            providers.domain_name(name)
    assert providers.domain_name("EXAMPLE.ORG.") == "example.org"
    assert not providers._public_https("http://example.org/")
    assert not providers._public_https("https://127.0.0.1/")
    assert providers._public_https("https://www.wikidata.org/w/api.php")
