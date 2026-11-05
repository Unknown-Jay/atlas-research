"""Passive, bounded public OSINT transforms. No arbitrary URL fetching.

Research findings are candidates for analyst review, not proof of identity or
ownership. No port scanning, account enumeration, or private contact harvesting.
"""
import ipaddress
import re
import time
from urllib.parse import urlparse, quote
import httpx
from fastapi import HTTPException

USER_AGENT = "AtlasResearch/0.4 (+local research application; contact via your operator)"
API = "https://www.wikidata.org/w/api.php"
DNS = "https://dns.google/resolve"
CT = "https://crt.sh/"
IANA = "https://data.iana.org/rdap/dns.json"
CACHE: dict[tuple, tuple[float, dict | list]] = {}
CACHE_SECONDS = 600
MAX_BYTES = 2_000_000
MAX_FINDINGS = 30
WIKI_PROPS = {
    "P17": ("country", "Place"), "P159": ("headquarters location", "Place"),
    "P131": ("located in administrative entity", "Place"), "P112": ("founded by", "Person"),
    "P169": ("chief executive (Wikidata statement)", "Person"),
    "P127": ("owned by (Wikidata statement)", "Organization"),
    "P749": ("parent organization", "Organization"), "P355": ("subsidiary", "Organization"),
    "P463": ("member of", "Organization"), "P361": ("part of", "Organization"),
    "P856": ("official website", "Website"),
}


def domain_name(raw: str) -> str:
    value = raw.strip().lower().rstrip(".")
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError:
        raise HTTPException(422, "Invalid domain name") from None
    if len(value) > 253 or len(value) < 3 or "." not in value:
        raise HTTPException(422, "Expected a fully qualified domain")
    if _is_ip(value):
        raise HTTPException(422, "Expected a domain, not an IP address")
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in value.split(".")):
        raise HTTPException(422, "Invalid DNS label")
    if value.endswith((".local", ".internal", ".localhost", ".test", ".invalid", ".example")):
        raise HTTPException(422, "Private/test names cannot be queried")
    return value


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _public_https(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        return False
    if _is_ip(host) or host in {"localhost"} or "." not in host:
        return False
    if host.endswith((".local", ".internal", ".localhost", ".test", ".invalid", ".example")):
        return False
    return parsed.port in {None, 443}


async def fetch_json(url: str, *, params: dict | None = None, cache_key: tuple | None = None):
    """Fixed-provider JSON only; small responses, timeout, no redirects.

    Caller is responsible for URL selection. Never pass user-entered URLs.
    """
    if not _public_https(url):
        raise HTTPException(422, "Provider endpoint is not a public HTTPS host")
    key = cache_key or (url, tuple(sorted((params or {}).items())))
    cached = CACHE.get(key)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False,
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                                     trust_env=False) as client:
            async with client.stream("GET", url, params=params) as response:
                if response.is_redirect:
                    raise HTTPException(502, "Provider redirected unexpectedly; try again later")
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise HTTPException(502, "Provider response exceeded 2 MB")
                import json
                try:
                    result = json.loads(data)
                except ValueError:
                    raise HTTPException(502, "Provider response was not valid JSON") from None
    except HTTPException:
        raise
    except (httpx.RequestError, httpx.HTTPStatusError) as exc:
        raise HTTPException(502, f"Provider request failed: {type(exc).__name__}") from None
    CACHE[key] = (time.monotonic() + CACHE_SECONDS, result)
    if len(CACHE) > 256:
        for old in list(CACHE)[:64]:
            CACHE.pop(old, None)
    return result


def finding(type_: str, label: str, relation: str, url: str, citation: str, notes: str, external_id: str = ""):
    return {"type": type_, "label": str(label)[:130], "relation": relation, "sourceUrl": url,
            "citation": citation[:600], "notes": notes[:4000], "externalId": external_id}


async def wikidata_search(query: str):
    data = await fetch_json(API, params={"action": "wbsearchentities", "format": "json", "language": "en",
                                         "limit": "6", "search": query})
    matches = []
    for row in (data.get("search", []) if isinstance(data, dict) else [])[:6]:
        qid = str(row.get("id", ""))
        if re.fullmatch(r"Q\d+", qid):
            matches.append({"id": qid, "label": str(row.get("label") or qid)[:130],
                            "description": str(row.get("description") or "")[:200]})
    return {"provider": "Wikidata", "matches": matches, "notice": "Select the correct identity before importing findings."}


async def wikidata_entity(qid: str):
    if not re.fullmatch(r"Q\d{1,15}", qid):
        raise HTTPException(422, "Invalid Wikidata identifier")
    data = await fetch_json(API, params={"action": "wbgetentities", "format": "json", "languages": "en",
                                         "props": "claims|labels", "ids": qid})
    entity = data.get("entities", {}).get(qid, {})
    if not entity or "missing" in entity:
        raise HTTPException(404, "Wikidata identity not found")
    claims = []
    for prop, (relation, kind) in WIKI_PROPS.items():
        for entry in entity.get("claims", {}).get(prop, [])[:7]:
            if entry.get("rank") == "deprecated" or entry.get("mainsnak", {}).get("snaktype") != "value":
                continue
            value = entry.get("mainsnak", {}).get("datavalue", {}).get("value")
            if prop == "P856":
                if isinstance(value, str) and value.startswith(("https://", "http://")):
                    claims.append((kind, value, relation, prop, str(entry.get("id", "")), ""))
            elif isinstance(value, dict) and re.fullmatch(r"Q\d+", str(value.get("id", ""))):
                claims.append((kind, str(value["id"]), relation, prop, str(entry.get("id", "")), str(value["id"])))
            if len(claims) >= 60:
                break
    ids = list(dict.fromkeys(c[-1] for c in claims if c[-1]))[:40]
    labels = {}
    if ids:
        targets = await fetch_json(API, params={"action": "wbgetentities", "format": "json", "languages": "en",
                                                    "props": "labels", "ids": "|".join(ids)})
        labels = {k: v.get("labels", {}).get("en", {}).get("value", k) for k, v in targets.get("entities", {}).items()}
    url = f"https://www.wikidata.org/wiki/{qid}"
    rows = []
    for kind, label, relation, prop, statement, external in claims[:MAX_FINDINGS]:
        text = labels.get(label, label)
        rows.append(finding(kind, text, relation, url,
                            f"Wikidata {qid} / {prop} / {statement}"[:600],
                            "Wikidata statement is not independent verification; inspect qualifiers, references and dates.",
                            external))
    return {"provider": "Wikidata", "qid": qid, "findings": rows,
            "notice": "Researcher must review identity, qualifications, and supporting sources."}


async def rdap(domain: str):
    domain = domain_name(domain)
    bootstrap = await fetch_json(IANA)
    tld = domain.split(".")[-1]
    base_url = None
    for record in bootstrap.get("services", []):
        if isinstance(record, list) and len(record) == 2 and tld in record[0]:
            base_url = next((url for url in record[1] if _public_https(url)), None)
            break
    if not base_url:
        raise HTTPException(404, "No public RDAP registry was located for this TLD")
    url = base_url.rstrip("/") + "/domain/" + quote(domain)
    # Base URLs are from IANA's published registry list; user input is a validated DNS name.
    data = await fetch_json(url)
    rows = []
    for ns in data.get("nameservers", [])[:25]:
        value = ns.get("ldhName") or ns.get("unicodeName") or ""
        try:
            name = domain_name(value)
        except HTTPException:
            continue
        rows.append(finding("Domain", name, "RDAP nameserver", url, "RDAP nameserver record",
                            "Nameserver does not establish domain ownership."))
    for entity in data.get("entities", [])[:50]:
        if "registrar" not in (entity.get("roles") or []):
            continue
        card = (entity.get("vcardArray") or [None, []])
        fields = card[1] if len(card) > 1 and isinstance(card[1], list) else []
        name = next((str(f[3]) for f in fields if isinstance(f, list) and len(f) > 3 and f[0] in {"fn", "org"}), "")
        name = name or str(entity.get("handle", ""))
        if name:
            rows.append(finding("Organization", name, "domain registrar", url, "RDAP registrar entry",
                                "A registrar is NOT necessarily the registrant or owner."))
    # Only public registry event dates/statuses are summarized; contact details
    # and registrant identity are deliberately excluded.
    date_actions = {"registration": "registeredAt", "expiration": "expiresAt",
                    "last changed": "lastChangedAt", "last update of rdap database": "rdapUpdatedAt"}
    metadata = {"registryRdapUrl": url}
    for event in data.get("events", [])[:40]:
        if not isinstance(event, dict):
            continue
        action = str(event.get("eventAction") or "").lower()
        date = str(event.get("eventDate") or "")[:48]
        if action in date_actions and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[^\s]{1,35})?", date):
            metadata.setdefault(date_actions[action], date)
    metadata["rdapStatus"] = [v[:80] for v in (data.get("status") or [])[:10]
                              if isinstance(v, str)]
    return {"provider": "RDAP", "subject": domain, "findings": rows[:MAX_FINDINGS],
            "metadata": metadata,
            "notice": "Nameserver, registrar, and registry event summaries only; personal contact details are ignored. RDAP records are not proof of current control."}


async def certificate_transparency(domain: str):
    domain = domain_name(domain)
    source = f"https://crt.sh/?q={quote('%.' + domain)}"
    data = await fetch_json(CT, params={"q": "%." + domain, "output": "json"})
    if not isinstance(data, list):
        raise HTTPException(502, "Unexpected certificate transparency response")
    seen, rows = set(), []
    for record in data[:3000]:
        for line in re.split(r"[\n,]", str(record.get("name_value") or record.get("common_name") or "")):
            name = line.strip().lstrip("*.")
            try:
                name = domain_name(name)
            except HTTPException:
                continue
            if name == domain or not name.endswith("." + domain) or name in seen:
                continue
            seen.add(name)
            rows.append(finding("Domain", name, "appears in certificate", source,
                                f"crt.sh certificate {record.get('id', 'unknown')}",
                                "A certificate listing may be historical; it does not prove live DNS or common ownership."))
            if len(rows) >= MAX_FINDINGS:
                break
        if len(rows) >= MAX_FINDINGS:
            break
    return {"provider": "crt.sh CT", "subject": domain, "findings": rows,
            "notice": "Certificate transparency names require independent verification."}


async def dns_lookup(domain: str, record: str):
    domain = domain_name(domain) if not domain.endswith(".in-addr.arpa") else domain
    if record not in {"A", "AAAA", "MX", "NS", "CNAME", "PTR"}:
        raise HTTPException(422, "Unsupported DNS record type")
    if domain.endswith(".in-addr.arpa") and (record != "PTR" or not re.fullmatch(r"(?:\d{1,3}\.){4}in-addr\.arpa", domain)):
        raise HTTPException(422, "Invalid reverse DNS query")
    return await fetch_json(DNS, params={"name": domain, "type": record})
