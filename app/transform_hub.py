"""Atlas v0.30.9: a reviewed, server-installed transform SDK and discovery hub.

Adapters are *statically installed Python code*, not arbitrary browser-supplied URLs,
modules, scripts, or uploaded extensions. Every adapter receives only an immutable
context and entity label; results are candidates for the existing analyst review UI.
Never write graph nodes or relationships from an adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Awaitable, Callable, Protocol
from urllib.parse import urlsplit
import os
import re
import ipaddress

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import provider_usage, censys_platform, commercial_intelligence, infrastructure_expansion, infrastructure_intel, intelligence_sources, osint_transforms, shodan_intelligence, social_intel, spiderfoot_intelligence, securitytrails_history, threat_intelligence, corporate_compliance
from . import historical_web_intelligence
from . import official_documents_intelligence
from . import conflict_event_intelligence
from . import political_violence_intelligence
from . import humanitarian_indicators
from . import blockchain_intelligence, corporate_ownership


class HubExecutionRequest(BaseModel):
    transformId: str = Field(min_length=2, max_length=64, pattern=r'^[a-z][a-z0-9_-]+$')
    nodeId: str = Field(min_length=1, max_length=100)
    projectVersion: int = Field(ge=1)
    allowPaid: bool = False


@dataclass(frozen=True)
class TransformContext:
    project_id: str
    node_id: str
    entity_type: str
    allow_paid: bool = False


@dataclass(frozen=True)
class TransformManifest:
    id: str
    name: str
    provider: str
    description: str
    input_types: tuple[str, ...]
    output_types: tuple[str, ...]
    cost: str = 'public'  # public, keyed, billable, optional-paid
    secrets: tuple[str, ...] = ()
    disable_group: str = ''


class TransformAdapter(Protocol):
    """SDK contract: no database/session or arbitrary URL access is passed in."""
    manifest: TransformManifest

    async def lookup(self, value: str, *, context: TransformContext) -> dict: ...


@dataclass(frozen=True)
class InstalledAdapter:
    manifest: TransformManifest
    handler: Callable[[str, TransformContext], Awaitable[dict]]

    async def lookup(self, value: str, *, context: TransformContext) -> dict:
        return await self.handler(value, context)


async def _public(provider: str, value: str, _context: TransformContext) -> dict:
    return await intelligence_sources.inspect(provider, value)


async def _corporate_structure(lei: str, _context: TransformContext) -> dict:
    return await corporate_ownership.inspect(lei)


async def _infra(provider: str, value: str, _context: TransformContext) -> dict:
    return await infrastructure_intel.inspect(provider, value)


async def _commercial(provider: str, value: str, context: TransformContext) -> dict:
    return await commercial_intelligence.inspect(provider, value, allow_paid=context.allow_paid)


async def _discovery(value: str, _context: TransformContext) -> dict:
    return await osint_transforms.username_discovery(value)


async def _social(provider: str, value: str, _context: TransformContext) -> dict:
    return await social_intel.inspect_username(value, provider)


async def _internetdb(value: str, _context: TransformContext) -> dict:
    return await shodan_intelligence.internetdb(value)


async def _shodan_host(value: str, _context: TransformContext) -> dict:
    return await shodan_intelligence.shodan_host(value)


async def _spiderfoot_completed(value: str, context: TransformContext) -> dict:
    return await spiderfoot_intelligence.completed_scan(value, context.entity_type)


async def _securitytrails_a(value: str, _context: TransformContext) -> dict:
    return await securitytrails_history.history(value, 'a')


async def _securitytrails_aaaa(value: str, _context: TransformContext) -> dict:
    return await securitytrails_history.history(value, 'aaaa')


async def _securitytrails_mx(value: str, _context: TransformContext) -> dict:
    return await securitytrails_history.history(value, 'mx')


async def _securitytrails_ns(value: str, _context: TransformContext) -> dict:
    return await securitytrails_history.history(value, 'ns')


async def _greynoise_community(value: str, _context: TransformContext) -> dict:
    return await threat_intelligence.greynoise_community(value)


async def _virustotal_ip_certificates(value: str, _context: TransformContext) -> dict:
    return await threat_intelligence.virustotal_ip_certificates(value)


async def _otx_pulse_chronology(value: str, _context: TransformContext) -> dict:
    return await threat_intelligence.otx_pulse_chronology(value)


async def _urlscan_scan_timeline(value: str, _context: TransformContext) -> dict:
    return await threat_intelligence.urlscan_scan_timeline(value)


async def _opencorporates_company_search(value: str, _context: TransformContext) -> dict:
    return await corporate_compliance.opencorporates_company_search(value)


async def _opensanctions_company_screen(value: str, _context: TransformContext) -> dict:
    return await corporate_compliance.opensanctions_company_screen(value)


async def _opensanctions_designation_history(value: str, _context: TransformContext) -> dict:
    return await corporate_compliance.opensanctions_designation_history(value)


async def _censys_host(value: str, _context: TransformContext) -> dict:
    return await censys_platform.host(value)


async def _censys_certificate(value: str, _context: TransformContext) -> dict:
    return await censys_platform.certificate(value)


async def _ct_issuance(value: str, _context: TransformContext) -> dict:
    return await infrastructure_expansion.certificate_issuance(value)


async def _rpki_origin(value: str, _context: TransformContext) -> dict:
    return await infrastructure_expansion.rpki_origin(value)




async def _wayback_history(value: str, context: TransformContext) -> dict:
    return await historical_web_intelligence.wayback(value, context.entity_type)


async def _commoncrawl_history(value: str, context: TransformContext) -> dict:
    return await historical_web_intelligence.common_crawl(value, context.entity_type)




async def _un_document_search(value: str, _context: TransformContext) -> dict:
    return await official_documents_intelligence.un_digital_library(value)


async def _reliefweb_reports(value: str, _context: TransformContext) -> dict:
    return await official_documents_intelligence.reliefweb_reports(value)




async def _ucdp_ged_events(value: str, _context: TransformContext) -> dict:
    return await conflict_event_intelligence.ucdp_ged(value)


async def _acled_country_events(value: str, _context: TransformContext) -> dict:
    return await conflict_event_intelligence.acled_country(value)


async def _gdelt_media_coverage(value: str, _context: TransformContext) -> dict:
    return await conflict_event_intelligence.gdelt_coverage(value)




async def _ucdp_one_sided(value: str, _context: TransformContext) -> dict:
    return await political_violence_intelligence.ucdp_one_sided(value)


async def _acled_civilian(value: str, _context: TransformContext) -> dict:
    return await political_violence_intelligence.acled_civilian(value)


async def _gtd_historical(value: str, _context: TransformContext) -> dict:
    return await political_violence_intelligence.gtd_historical(value)



async def _worldbank_structural(value: str, _context: TransformContext) -> dict:
    return await humanitarian_indicators.worldbank_structural(value)


async def _hdx_needs(value: str, _context: TransformContext) -> dict:
    return await humanitarian_indicators.hdx_humanitarian_needs(value)


async def _unhcr_population(value: str, _context: TransformContext) -> dict:
    return await humanitarian_indicators.unhcr_refugee_population(value)



async def _bitcoin_address_snapshot(value: str, _context: TransformContext) -> dict:
    return await blockchain_intelligence.bitcoin_address(value)


async def _bitcoin_transaction_detail(value: str, _context: TransformContext) -> dict:
    return await blockchain_intelligence.bitcoin_transaction(value)


async def _ethereum_address_snapshot(value: str, _context: TransformContext) -> dict:
    return await blockchain_intelligence.ethereum_address(value)

def _install(manifest: TransformManifest,
             handler: Callable[[str, TransformContext], Awaitable[dict]]) -> InstalledAdapter:
    if manifest.cost not in {'public', 'keyed', 'billable', 'optional-paid'}:
        raise ValueError('Invalid installed transform cost model')
    if not manifest.input_types or not manifest.output_types or not manifest.id:
        raise ValueError('Installed transforms must declare inputs, outputs and an ID')
    return InstalledAdapter(manifest, handler)


def _wrapper(runner, provider: str):
    async def lookup(value: str, context: TransformContext):
        return await runner(provider, value, context)
    return lookup


# A fixed, reviewed registry: no runtime imports, client-supplied endpoints,
# arbitrary Python code, or executable manifests. A future third-party SDK
# can use this protocol after a trusted installation and code review.
ADAPTERS: dict[str, InstalledAdapter] = {}


def _built_in(manifest: TransformManifest, handler):
    if manifest.id in ADAPTERS:
        raise RuntimeError('Duplicate built-in transform ID')
    ADAPTERS[manifest.id] = _install(manifest, handler)


# v0.36.0: saved Dataset identifiers must carry chain prefix; no ownership inference.
_built_in(TransformManifest('bitcoin_address_snapshot', 'Bitcoin address snapshot', 'bitcoin_esplora',
    'Bitcoin mainnet Esplora address stats and up to 12 recent confirmed transactions; two bounded public GETs.',
    ('Dataset',), ('Dataset',), cost='public'), _bitcoin_address_snapshot)
_built_in(TransformManifest('bitcoin_transaction_detail', 'Bitcoin transaction detail', 'bitcoin_esplora',
    'Single mainnet Bitcoin transaction metadata lookup by explicit BTC TX label; no broadcast.',
    ('Dataset',), ('Dataset',), cost='public'), _bitcoin_transaction_detail)
_built_in(TransformManifest('ethereum_address_snapshot', 'Ethereum address snapshot', 'etherscan_v2',
    'Etherscan API V2 Ethereum-mainnet native balance and up to 12 external transactions; two keyed GETs.',
    ('Dataset',), ('Dataset',), cost='keyed', secrets=('ATLAS_ETHERSCAN_API_KEY',)), _ethereum_address_snapshot)


# v0.35.4: humanitarian/structural observations remain separate from conflict events.
_built_in(TransformManifest('worldbank_structural_indicators', 'World Bank structural indicators', 'worldbank',
    'One public country WDI query for population, GDP per capita and inflation; annual observations, not causal conclusions.',
    ('Place',), ('Document',), cost='public'), _worldbank_structural)
_built_in(TransformManifest('hdx_humanitarian_needs', 'HDX HAPI humanitarian needs', 'hdx_hapi',
    'One country-scoped first page of OCHA humanitarian needs; overlapping sector populations must never be summed.',
    ('Place',), ('Document',), cost='keyed', secrets=('ATLAS_HDX_APP_IDENTIFIER',)), _hdx_needs)
_built_in(TransformManifest('unhcr_refugee_population', 'UNHCR refugee population observations', 'unhcr',
    'One analyst-initiated UNHCR country-of-asylum data page, not total displaced population or a continuous feed.',
    ('Place',), ('Document',), cost='public'), _unhcr_population)


# v0.35.3: separate civilian-targeting coding from historical GTD classifications.
_built_in(TransformManifest('ucdp_one_sided_violence', 'UCDP GED one-sided violence', 'ucdp',
    'One version-pinned UCDP country page for coded intentional violence against civilians; not a terrorism classification.',
    ('Place',), ('Event',), cost='keyed', secrets=('ATLAS_UCDP_API_TOKEN',)), _ucdp_one_sided)
_built_in(TransformManifest('acled_violence_against_civilians', 'ACLED violence against civilians', 'acled',
    'One 90-day country page restricted to ACLED Violence against civilians; not judicial or terrorism attribution.',
    ('Place',), ('Event',), cost='keyed', secrets=('ATLAS_ACLED_ACCESS_TOKEN',)), _acled_civilian)
_built_in(TransformManifest('gtd_licensed_historical_archive', 'GTD licensed historical incident archive', 'gtd_local',
    'Read-only, country-filtered preview of a separately licensed local GTD CSV; no GTD data bundled.',
    ('Place',), ('Event',), cost='keyed', secrets=('ATLAS_GTD_CSV_PATH',)), _gtd_historical)


# v0.35.2: versioned conflict data and explicitly separate news coverage discovery.
_built_in(TransformManifest('ucdp_ged_country_events', 'UCDP GED coded conflict events', 'ucdp',
    'One token-authenticated, version-pinned country event sample (2025 by default); requires a UCDP country code.',
    ('Place',), ('Event',), cost='keyed',
    secrets=('ATLAS_UCDP_API_TOKEN',)), _ucdp_ged_events)
_built_in(TransformManifest('acled_country_events', 'ACLED country political events', 'acled',
    'One country-filtered 90-day coded political event sample; requires a current myACLED OAuth access token.',
    ('Place',), ('Event',), cost='keyed',
    secrets=('ATLAS_ACLED_ACCESS_TOKEN',)), _acled_country_events)
_built_in(TransformManifest('gdelt_news_coverage', 'GDELT international media coverage', 'gdelt',
    'One bounded news-index query over 14 days; articles are coverage signals, not verified conflict events.',
    ('Place', 'Organization', 'Event'), ('Document',), cost='public'), _gdelt_media_coverage)


# v0.35.1: fixed-endpoint official/humanitarian record discovery; review-only.
_built_in(TransformManifest('un_digital_library_documents', 'UN Digital Library document search', 'un_digital_library',
    'One public MARCXML search for UN bibliographic document records; no full-text or PDF retrieval.',
    ('Organization', 'Place', 'Event', 'Document'), ('Document',), cost='public'), _un_document_search)
_built_in(TransformManifest('reliefweb_humanitarian_reports', 'ReliefWeb humanitarian report search', 'reliefweb',
    'One approved-appname humanitarian report metadata query; preserves report authorship and original dates.',
    ('Organization', 'Place', 'Event', 'Document'), ('Document',), cost='keyed',
    secrets=('ATLAS_RELIEFWEB_APPNAME',)), _reliefweb_reports)


# v0.35.0: reviewed historical archive-index discovery; no page-body fetch or graph writes.
_built_in(TransformManifest('wayback_capture_history', 'Wayback Machine capture history', 'wayback',
    'Dated archive snapshots and index-digest change hints for a saved public Domain or Website.',
    ('Domain', 'Website'), ('Website',), cost='public'), _wayback_history)
_built_in(TransformManifest('commoncrawl_capture_index', 'Common Crawl historical URL index', 'commoncrawl',
    'Read-only lookup in the newest Common Crawl collection (2 metadata requests); no WARC download.',
    ('Domain', 'Website'), ('Dataset',), cost='public'), _commoncrawl_history)


# Each historical record type is a separate, confirmed one-request operation.
# This avoids spending four credits on a single analyst click.
# Extensions of existing threat providers; no duplicate registration of their
# original transforms. Every selection is a separate, single-request lookup.
_built_in(TransformManifest('greynoise_community', 'GreyNoise Community IP Context', 'greynoise',
    'Public Community API: observed scanning/RIOT context. Not attribution or compromise proof.',
    ('IP Address',), ('Dataset',), cost='public'), _greynoise_community)
_built_in(TransformManifest('virustotal_ip_certificates', 'VirusTotal IP Historical TLS Certificates', 'virustotal',
    'Existing-data relationship lookup: first 10 historical TLS certificates seen with a public IP; no submission.',
    ('IP Address',), ('Dataset',), cost='keyed',
    secrets=('ATLAS_VIRUSTOTAL_API_KEY',)), _virustotal_ip_certificates)
_built_in(TransformManifest('otx_pulse_chronology', 'OTX IP Pulse References', 'otx',
    'Community pulse references, modification times and provenance for an existing public IP indicator.',
    ('IP Address',), ('Dataset',), cost='keyed',
    secrets=('ATLAS_OTX_API_KEY',), disable_group='infrastructure_intel'), _otx_pulse_chronology)
_built_in(TransformManifest('urlscan_scan_timeline', 'urlscan.io Historical Scan Timeline', 'urlscan',
    'Read-only exact-domain archive search for recent indexed scan timestamps; never submits a URL.',
    ('Domain',), ('Dataset',), cost='keyed',
    secrets=('ATLAS_URLSCAN_API_KEY',)), _urlscan_scan_timeline)
# Optional company-register and company-only sanctions-screening lookups.
# Explicit one-request billable consent applies even if a user's key has free quota.
_built_in(TransformManifest('opencorporates_company_search', 'OpenCorporates company registry candidates', 'opencorporates',
    'One name search for jurisdiction/number-backed registry candidates; not proof of identity or ownership.',
    ('Organization',), ('Organization',), cost='billable',
    secrets=('ATLAS_OPENCORPORATES_API_TOKEN',)), _opencorporates_company_search)
_built_in(TransformManifest('opensanctions_company_screen', 'OpenSanctions company sanctions screening', 'opensanctions',
    'One sanctions-topic company-name screen; possible matches are not sanctions or legal determinations.',
    ('Organization',), ('Dataset',), cost='billable',
    secrets=('ATLAS_OPENSANCTIONS_API_KEY',)), _opensanctions_company_screen)
_built_in(TransformManifest(corporate_compliance.SANCTIONS_HISTORY_ID,
    'OpenSanctions candidate designation history', 'opensanctions',
    'One lookup for a selected candidate record, with reported authorities, jurisdictions and designation dates.',
    ('Dataset',), ('Dataset',), cost='billable',
    secrets=('ATLAS_OPENSANCTIONS_API_KEY',)), _opensanctions_designation_history)
_built_in(TransformManifest('securitytrails_a_history', 'SecurityTrails Historical A Records', 'securitytrails',
    'Credit-confirmed first-page historical IPv4 DNS observations and first/last-seen dates.',
    ('Domain',), ('IP Address',), cost='billable',
    secrets=('ATLAS_SECURITYTRAILS_API_KEY',)), _securitytrails_a)
_built_in(TransformManifest('securitytrails_aaaa_history', 'SecurityTrails Historical AAAA Records', 'securitytrails',
    'Credit-confirmed first-page historical IPv6 DNS observations and first/last-seen dates.',
    ('Domain',), ('IP Address',), cost='billable',
    secrets=('ATLAS_SECURITYTRAILS_API_KEY',)), _securitytrails_aaaa)
_built_in(TransformManifest('securitytrails_mx_history', 'SecurityTrails Historical MX Records', 'securitytrails',
    'Credit-confirmed first-page historical mail exchanger observations and first/last-seen dates.',
    ('Domain',), ('Domain',), cost='billable',
    secrets=('ATLAS_SECURITYTRAILS_API_KEY',)), _securitytrails_mx)
_built_in(TransformManifest('securitytrails_ns_history', 'SecurityTrails Historical NS Records', 'securitytrails',
    'Credit-confirmed first-page historical nameserver observations and first/last-seen dates.',
    ('Domain',), ('Domain',), cost='billable',
    secrets=('ATLAS_SECURITYTRAILS_API_KEY',)), _securitytrails_ns)
_built_in(TransformManifest('censys_host', 'Censys Platform Host Intelligence', 'censys',
    'Credit-consuming read-only Censys Platform v3 host asset lookup: observed services, DNS and TLS fingerprints.',
    ('IP Address',), ('Dataset', 'Domain'), cost='billable',
    secrets=('ATLAS_CENSYS_API_TOKEN',)), _censys_host)
_built_in(TransformManifest('censys_certificate', 'Censys Platform Certificate Lookup', 'censys',
    'Credit-consuming read-only certificate lookup by exact SHA-256 fingerprint stored as a Dataset entity.',
    ('Dataset',), ('Dataset', 'Domain'), cost='billable',
    secrets=('ATLAS_CENSYS_API_TOKEN',)), _censys_certificate)
_built_in(TransformManifest('ct_issuance_context', 'CT certificate issuance context', 'crtsh',
    'Historical CT-listed certificate issuer/validity observations and explicitly named hostnames; no DNS scans.',
    ('Domain',), ('Dataset', 'Domain'), cost='public'), _ct_issuance)
_built_in(TransformManifest('rpki_origin_validation', 'RIPEstat RPKI origin validation', 'ripestat',
    'Check observed IP prefix and origin ASN against current RPKI ROAs; separate from existing RIPEstat routing.',
    ('IP Address',), ('Dataset',), cost='public'), _rpki_origin)
_built_in(TransformManifest('spiderfoot_completed', 'SpiderFoot completed scan review', 'spiderfoot',
    'Read-only candidates from the newest completed SpiderFoot OSS scan matching this saved entity; no scan execution.',
    ('Domain', 'IP Address', 'Email', 'Username'),
    ('Domain', 'IP Address', 'Email', 'Username', 'Website', 'Organization', 'Phone', 'Person'),
    secrets=('ATLAS_SPIDERFOOT_URL',)), _spiderfoot_completed)
_built_in(TransformManifest('shodan_internetdb', 'Shodan InternetDB IP lookup', 'shodan_internetdb',
    'Read-only public IPv4 index: observed ports, hostnames, CPEs and unverified CVE hints. No live scan.',
    ('IP Address',), ('Dataset', 'Domain'), cost='public'), _internetdb)
_built_in(TransformManifest('shodan_host', 'Shodan Host Intelligence', 'shodan_host',
    'Keyed read-only IPv4 host metadata (minified); no search, scanning or paid credits triggered by Atlas.',
    ('IP Address',), ('Dataset', 'Domain'), cost='keyed',
    secrets=('ATLAS_SHODAN_API_KEY',)), _shodan_host)
_built_in(TransformManifest('rdap', 'RDAP registration', 'rdap',
    'Public domain registration records; not proof of domain control.', ('Domain',),
    ('Organization', 'Domain'), disable_group='infrastructure_intel'), _wrapper(_infra, 'rdap'))
_built_in(TransformManifest('ripestat', 'RIPEstat routing', 'ripestat',
    'Observed public routing data; not ownership or attribution.', ('IP Address', 'Dataset'),
    ('Organization', 'Dataset', 'IP Address')), _wrapper(_public, 'ripestat'))
_built_in(TransformManifest('gleif', 'GLEIF legal entities', 'gleif',
    'Legal entity name search; compare LEI and jurisdiction before any merge.', ('Organization',),
    ('Organization',)), _wrapper(_public, 'gleif'))
_built_in(TransformManifest(corporate_ownership.TRANSFORM_ID, 'GLEIF corporate structure', 'gleif',
    'Reported direct and ultimate accounting consolidating parents for a saved LEI.',
    ('Organization',), ('Organization',)), _corporate_structure)
_built_in(TransformManifest('bluesky', 'Bluesky public account', 'bluesky',
    'Exact public account handle, not real-world identity.', ('Username',),
    ('Website',)), _wrapper(_public, 'bluesky'))
_built_in(TransformManifest('mastodon', 'Mastodon public account', 'mastodon',
    'Exact public account on supported instances only.', ('Username',),
    ('Website',)), _wrapper(_public, 'mastodon'))
_built_in(TransformManifest('username_discovery', 'Public username discovery', 'username_discovery',
    'Bounded exact public checks and unverified profile candidates.', ('Username',),
    ('Website',)), _discovery)
_built_in(TransformManifest('github', 'GitHub exact profile', 'github',
    'Public GitHub account matching one handle, not a person.', ('Username',),
    ('Website',)), _wrapper(_social, 'github'))
_built_in(TransformManifest('gitlab', 'GitLab exact profile', 'gitlab',
    'Public GitLab account matching one handle, not a person.', ('Username',),
    ('Website',)), _wrapper(_social, 'gitlab'))
_built_in(TransformManifest('otx', 'OTX threat context', 'otx',
    'Community intelligence mentions; not attribution.', ('Domain', 'IP Address'),
    ('Domain', 'IP Address', 'Website', 'Dataset'), cost='keyed',
    secrets=('ATLAS_OTX_API_KEY',), disable_group='infrastructure_intel'), _wrapper(_infra, 'otx'))
_built_in(TransformManifest('abuseipdb', 'AbuseIPDB context', 'abuseipdb',
    'Public IP abuse reports; not proof of individual misconduct.', ('IP Address',),
    ('IP Address', 'Organization'), cost='keyed',
    secrets=('ATLAS_ABUSEIPDB_API_KEY',), disable_group='infrastructure_intel'), _wrapper(_infra, 'abuseipdb'))
_built_in(TransformManifest('hunter', 'Hunter domain contacts', 'hunter',
    'Professional email candidates; may use billable credits.', ('Domain',),
    ('Email',), cost='billable', secrets=('ATLAS_HUNTER_API_KEY',)), _wrapper(_commercial, 'hunter'))
_built_in(TransformManifest('twilio', 'Twilio phone metadata', 'twilio',
    'Basic phone validation; optional credit-using line-type metadata.', ('Phone',),
    ('Phone', 'Organization', 'Place'), cost='optional-paid',
    secrets=('ATLAS_TWILIO_API_KEY', 'ATLAS_TWILIO_API_SECRET')), _wrapper(_commercial, 'twilio'))
_built_in(TransformManifest('virustotal', 'VirusTotal existing report', 'virustotal',
    'Already indexed domain metadata; no new scanning or submission.', ('Domain',),
    ('Domain', 'IP Address', 'Website'), cost='keyed',
    secrets=('ATLAS_VIRUSTOTAL_API_KEY',)), _wrapper(_commercial, 'virustotal'))
_built_in(TransformManifest('urlscan', 'urlscan.io public archive', 'urlscan',
    'Search already published domain scans; no new scan is submitted.', ('Domain',),
    ('Website', 'Domain', 'IP Address'), cost='keyed',
    secrets=('ATLAS_URLSCAN_API_KEY',)), _wrapper(_commercial, 'urlscan'))


def _disabled() -> set[str]:
    return {part.strip().lower() for part in os.getenv('ATLAS_DISABLED_CONNECTORS', '').split(',') if part.strip()}


def _configured(secret: str) -> bool:
    value = os.getenv(secret, '').strip()
    return bool(value) and not value.lower().startswith(('your_', 'replace_', 'example_'))


def availability(adapter: InstalledAdapter) -> tuple[bool, bool, str]:
    manifest = adapter.manifest
    disabled = _disabled()
    enabled = manifest.id not in disabled and manifest.provider not in disabled and manifest.disable_group not in disabled
    configured = all(_configured(secret) for secret in manifest.secrets)
    reason = 'Disabled by administrator' if not enabled else 'Provider credentials not configured' if not configured else ''
    if enabled and configured and manifest.cost == 'billable' and os.getenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0') != '1':
        reason = 'Billable lookups are disabled in Atlas settings'
    return enabled, configured, reason


# Stable discovery taxonomy; categories are independent of per-investigation applicability.
HUB_CATEGORIES = (
    ('blockchain', 'Blockchain & Transactions'),
    ('identity', 'People, Identity & Contacts'),
    ('organizations', 'Companies & Organizations'),
    ('domains', 'Domains & Web'),
    ('infrastructure', 'Infrastructure & Cyber'),
    ('social', 'Social & Digital Footprints'),
    ('geospatial', 'Geospatial & Locations'),
    ('conflict', 'Conflict & Humanitarian'),
    ('history', 'Historical & Temporal'),
    ('evidence', 'Evidence & Investigations'),
)


def hub_categories(manifest: TransformManifest) -> list[str]:
    """Deterministic use-case groupings for *all* server-installed adapters."""
    name = (manifest.id + ' ' + manifest.provider).lower()
    types = set(manifest.input_types)
    groups = set()
    if any(word in name for word in ('bitcoin', 'ethereum', 'etherscan')):
        groups.add('blockchain')
    if types & {'Person', 'Phone', 'Email'} or any(word in name for word in ('hunter', 'twilio')):
        groups.add('identity')
    if 'Organization' in types or any(word in name for word in ('opencorporates', 'gleif', 'sanctions')):
        groups.add('organizations')
    if types & {'Domain', 'Website'} or any(word in name for word in ('wayback', 'commoncrawl')):
        groups.add('domains')
    if 'IP Address' in types or any(word in name for word in ('shodan', 'censys', 'greynoise', 'rpki', 'spiderfoot', 'virustotal', 'otx', 'abuseipdb')):
        groups.add('infrastructure')
    if 'Username' in types or any(word in name for word in ('github', 'gitlab', 'bluesky', 'mastodon')):
        groups.add('social')
    if 'Place' in types:
        groups.add('geospatial')
    if any(word in name for word in ('ucdp', 'acled', 'gdelt', 'gtd', 'hdx', 'unhcr', 'reliefweb', 'worldbank', 'un_digital')):
        groups.add('conflict')
    if any(word in name for word in ('histor', 'chronolog', 'timeline', 'wayback', 'commoncrawl', 'issuance')):
        groups.add('history')
    if types & {'Dataset', 'Document', 'Event'}:
        groups.add('evidence')
    if not groups:
        groups.add('evidence')
    return [key for key, _ in HUB_CATEGORIES if key in groups]


# v0.36.6: conservative, network-free applicability checks. A matching *type*
# is only a candidate; it is never proof that a provider can accept a label.
# These checks do not contact providers or promise that a lookup will return data.
_DOMAIN_RE = re.compile(r'(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', re.I)
_EMAIL_RE = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
_HANDLE_RE = re.compile(r'^[a-zA-Z0-9_][a-zA-Z0-9_.-]{1,79}$')
_HEX64_RE = re.compile(r'^[0-9a-fA-F]{64}$')
# Provider-scoped account formats. A valid string is not proof an account exists.
_GITHUB_HANDLE_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z')
_GITLAB_HANDLE_RE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,253}[A-Za-z0-9_]\Z')
_MASTODON_ACCOUNT_RE = re.compile(r'@?([A-Za-z0-9_]{1,64})@([A-Za-z0-9.-]+)\Z')



def applicability(manifest: TransformManifest, entity_type: str, label: object, *, external_id: object = '') -> tuple[str, str]:
    """Return (ready|needs_review|invalid, explanation), never provider results.

    Provider-specific formats are checked first; ambiguous Dataset/Place values
    do not become runnable matches merely by sharing a broad entity type.
    """
    if entity_type not in manifest.input_types:
        return 'invalid', 'Entity type is not accepted by this transform'
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 130 or any(ord(c) < 32 for c in label):
        return 'invalid', 'Empty, oversized, or unsafe entity label'
    value = label.strip()
    identity = manifest.id
    if identity == corporate_compliance.SANCTIONS_HISTORY_ID:
        try:
            corporate_compliance.designation_candidate_id(value)
        except HTTPException as exc:
            return 'invalid', exc.detail
        return 'ready', 'Candidate record ID format validated; identity requires independent verification'
    if identity == corporate_ownership.TRANSFORM_ID:
        try:
            corporate_ownership.input_lei(value, external_id)
        except HTTPException as exc:
            return 'invalid', exc.detail
        return 'ready', 'LEI checksum validated; verify that the LEI identifies the selected entity'
    if identity in {'bitcoin_address_snapshot', 'bitcoin_transaction_detail', 'ethereum_address_snapshot'}:
        checker = {'bitcoin_address_snapshot': blockchain_intelligence.btc_address,
                   'bitcoin_transaction_detail': blockchain_intelligence.btc_txid,
                   'ethereum_address_snapshot': blockchain_intelligence.eth_address}[identity]
        try:
            checker(value)
        except HTTPException:
            return 'invalid', 'Expected a validated, explicitly chain-prefixed identifier'
        return 'ready', 'Chain identifier format validated; on-chain identity is not attributed'
    if identity == 'censys_certificate':
        if not _HEX64_RE.fullmatch(value.removeprefix('SHA256:').strip()):
            return 'invalid', 'Requires a SHA-256 certificate fingerprint, not a generic Dataset'
        return 'ready', 'Certificate fingerprint format validated'
    if entity_type == 'Dataset':
        if identity == 'ripestat':
            return 'needs_review', 'Dataset value needs an explicit IP address or prefix; use a typed IP Address'
        return 'needs_review', 'Dataset subtype is not established from the entity type alone'
    if entity_type == 'IP Address':
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            return 'invalid', 'Not a valid IP address'
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            return 'invalid', 'Provider lookup requires a publicly routable IP address'
        if identity in {'shodan_host', 'shodan_internetdb'} and ip.version != 4:
            return 'invalid', 'This provider only accepts IPv4 addresses'
        return 'ready', 'Public IP format validated (not proof of a provider observation)'
    if entity_type == 'Domain':
        domain = value.rstrip('.').lower()
        if not _DOMAIN_RE.fullmatch(domain):
            return 'invalid', 'Expected a DNS domain without scheme, path, or wildcards'
        return 'ready', 'Domain syntax validated (not a DNS existence check)'
    if entity_type == 'Website':
        try:
            parsed = urlsplit(value)
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError()
            if not _DOMAIN_RE.fullmatch(parsed.hostname):
                raise ValueError()
        except ValueError:
            return 'invalid', 'Expected a public HTTP(S) URL with a valid domain'
        return 'ready', 'Website URL format validated'
    if entity_type == 'Email':
        if not _EMAIL_RE.fullmatch(value):
            return 'invalid', 'Not a valid-looking email address'
        return 'ready', 'Email syntax validated; mailbox existence is not established'
    if entity_type == 'Phone':
        if not re.fullmatch(r'\+[1-9][0-9]{6,14}', value):
            return 'invalid', 'Expected an international E.164 phone number'
        return 'ready', 'E.164 syntax validated; number activity is not established'
    if entity_type == 'Username':
        if identity == 'mastodon':
            match = _MASTODON_ACCOUNT_RE.fullmatch(value)
            if not match:
                return 'invalid', 'Mastodon requires user@instance with a valid account and host'
            if not _DOMAIN_RE.fullmatch(match.group(2)):
                return 'invalid', 'Mastodon instance is not a valid public domain'
            return 'ready', 'Mastodon account and instance syntax validated; existence is unknown'
        if identity == 'bluesky':
            handle = value.removeprefix('@')
            if not _DOMAIN_RE.fullmatch(handle):
                return 'invalid', 'Bluesky requires a syntactically valid DNS-style account handle'
            return 'ready', 'Bluesky handle syntax validated; account existence is unknown'
        if identity == 'github':
            if not _GITHUB_HANDLE_RE.fullmatch(value):
                return 'invalid', 'GitHub username must be 1–39 letters, digits, or single interior hyphens'
            return 'ready', 'GitHub username syntax validated; the account may not exist'
        if identity == 'gitlab':
            if not _GITLAB_HANDLE_RE.fullmatch(value) or '..' in value or value.endswith(('.', '-')):
                return 'invalid', 'GitLab username has invalid length, punctuation, or separators'
            return 'ready', 'GitLab username syntax validated; the account may not exist'
        if not _HANDLE_RE.fullmatch(value):
            return 'invalid', 'Username contains unsupported characters or is too short'
        return 'ready', 'Generic handle syntax validated; individual providers may differ'
    if entity_type == 'Place' and identity in {
        'ucdp_one_sided_violence', 'ucdp_ged_country_events', 'acled_violence_against_civilians',
        'acled_country_events', 'gtd_licensed_historical_archive', 'worldbank_structural_indicators',
        'hdx_humanitarian_needs', 'unhcr_refugee_population'}:
        # No single universal code system: UCDP, ACLED, World Bank and UNHCR
        # resolve countries differently. Never mark a label ready solely because
        # it looks like a country, and never silently map geopolitical entities.
        if not (2 <= len(value) <= 80 and any(c.isalpha() for c in value) and
                all(c.isalpha() or c in " .'-’" for c in value)):
            return 'invalid', 'Expected a country name or code, not a URL, number, or structured identifier'
        return 'needs_review', 'Country identity and provider-specific code require verification'
    if entity_type in {'Person','Organization','Place','Event','Document'}:
        if len(value) < 3:
            return 'invalid', 'Label is too short for a meaningful lookup'
        return 'ready', 'Usable search label; a returned match is not confirmed identity'
    return 'needs_review', 'No authoritative validator is installed for this input subtype'


def project_applicability(nodes: list[dict]) -> dict:
    """A bounded snapshot, built exclusively from the server's saved project nodes."""
    if len(nodes) > 10000:
        raise HTTPException(413, 'Investigation is too large for catalogue applicability snapshot')
    output = {}
    for adapter in ADAPTERS.values():
        spec = adapter.manifest
        ready, review, invalid = [], [], 0
        invalid_examples = []  # bounded diagnostic previews, not another provider request
        for node in nodes:
            if node['type'] not in spec.input_types:
                continue
            status, reason = applicability(spec, node['type'], node['label'], external_id=node.get('externalId'))
            if status == 'ready':
                ready.append({'id': node['id'], 'type': node['type'], 'label': node['label'], 'reason': reason})
            elif status == 'needs_review':
                review.append({'id': node['id'], 'type': node['type'], 'label': node['label'], 'reason': reason})
            else:
                invalid += 1
                if len(invalid_examples) < 12:
                    invalid_examples.append({'id': node['id'], 'type': node['type'],
                                             'label': node['label'], 'reason': reason})
        enabled, configured, block = availability(adapter)
        output[spec.id] = {'readyCount': len(ready), 'reviewCount': len(review),
                           'invalidCount': invalid, 'invalidExamples': invalid_examples,
                           'readyNodes': ready, 'reviewNodes': review,
                           'runnableCount': len(ready) if enabled and configured and not block else 0,
                           'unavailableReason': block, 'configured': configured, 'enabled': enabled}
    return output


ATTEMPT_ERRORS = {
    'atlas_quota_exhausted': 'Atlas daily provider request limit reached.',
    'atlas_accounting_unavailable': 'Atlas provider request accounting is unavailable.',
    'provider_rate_limited': 'The provider rate-limited the lookup.',
    'provider_timeout': 'The provider lookup timed out.',
    'provider_error': 'The provider lookup or response could not be used.',
}


class AttemptFailure(HTTPException):
    """Safe diagnostic for an attempted operation, separate from input rejection."""

    def __init__(self, status_code: int, outcome: str):
        self.outcome = outcome
        super().__init__(status_code, ATTEMPT_ERRORS[outcome])


def catalog() -> dict:
    items = []
    for adapter in ADAPTERS.values():
        m = adapter.manifest
        enabled, configured, reason = availability(adapter)
        items.append({'id': m.id, 'name': m.name, 'provider': m.provider,
                      'description': m.description, 'inputTypes': list(m.input_types),
                      'outputTypes': list(m.output_types), 'cost': m.cost,
                      'requiresCredentials': bool(m.secrets), 'enabled': enabled,
                      'configured': configured, 'available': enabled and configured and not reason,
                      'unavailableReason': reason, 'reviewRequired': True,
                      'categories': hub_categories(m)})
    try:
        usage = provider_usage.summary(providers={item['provider'] for item in items})
    except HTTPException:
        usage = {'enabled': False, 'unavailable': True, 'providers': [],
                 'notice': 'Atlas provider request accounting is unavailable.'}
    return {'version': 2, 'execution': 'server-installed-only', 'transforms': items,
            'categories': [{'id': key, 'name': label} for key, label in HUB_CATEGORIES],
            'usage': usage,
            'notice': 'Findings are candidates; no graph changes occur until an analyst reviews and imports them.'}


_ALLOWED_TYPES = frozenset({'Domain', 'Website', 'IP Address', 'Phone', 'Organization', 'Person',
                           'Place', 'Event', 'Email', 'Username', 'Document', 'Dataset'})
_ALLOWED_CONFIDENCE = frozenset({'Documented', 'Probable', 'Unverified'})


def _safe_url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 1000:
        return ''
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            return ''
        if any(ord(c) < 32 for c in value):
            return ''
        return value
    except ValueError:
        return ''


FOLLOW_UP_RULES = {
    'gleif': (corporate_ownership.TRANSFORM_ID, 'api.gleif.org', 3,
              'Use the candidate LEI to inspect reported direct and ultimate accounting-consolidation parents.'),
    corporate_ownership.TRANSFORM_ID: (corporate_ownership.TRANSFORM_ID, 'api.gleif.org', 3,
                                      'Use the reported parent LEI to inspect the next link in the consolidation chain.'),
    'opensanctions_company_screen': (corporate_compliance.SANCTIONS_HISTORY_ID, 'www.opensanctions.org', 1,
                                    'Inspect the selected candidate record’s reported designation history.'),
}
MAX_FOLLOW_UPS = 5


def follow_up_previews(transform_id: str, findings: list[dict]) -> list[dict]:
    rule = FOLLOW_UP_RULES.get(transform_id)
    if rule is None:
        return []
    target_id, host, request_limit, reason = rule
    target = ADAPTERS[target_id].manifest
    previews, seen = [], set()
    for index, row in enumerate(findings):
        external_id = row['externalId']
        source = urlsplit(row['sourceUrl'])
        if (not row['citation'].strip() or not external_id or external_id in seen
                or source.scheme != 'https' or source.netloc != host):
            continue
        if target_id == corporate_ownership.TRANSFORM_ID and not external_id.startswith('lei:'):
            continue
        status, _ = applicability(target, row['type'], row['label'], external_id=external_id)
        if status != 'ready':
            continue
        if target_id == corporate_compliance.SANCTIONS_HISTORY_ID:
            record_id = corporate_compliance.designation_candidate_id(row['label'])
            if external_id != record_id or source.path != f'/entities/{record_id}/':
                continue
        seen.add(external_id)
        previews.append({'findingIndex': index, 'transformId': target_id, 'name': target.name,
                         'provider': target.provider, 'cost': target.cost, 'maxRequests': request_limit,
                         'reason': reason})
        if len(previews) == MAX_FOLLOW_UPS:
            break
    return previews


def normalize_result(manifest: TransformManifest, raw: dict, subject: str) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get('findings', []), list):
        raise HTTPException(502, 'Provider returned an invalid transform result')
    findings = []
    for item in raw.get('findings', [])[:25]:
        if not isinstance(item, dict):
            continue
        node_type = item.get('type')
        if node_type not in _ALLOWED_TYPES or node_type not in manifest.output_types:
            continue
        label = item.get('label')
        relation = item.get('relation')
        if not isinstance(label, str) or not label.strip() or not isinstance(relation, str) or not relation.strip():
            continue
        source_url = _safe_url(item.get('sourceUrl'))
        citation = item.get('citation') if isinstance(item.get('citation'), str) else ''
        notes = item.get('notes') if isinstance(item.get('notes'), str) else ''
        external_id = item.get('externalId') if isinstance(item.get('externalId'), str) else ''
        confidence = item.get('confidence', 'Unverified')
        if confidence not in _ALLOWED_CONFIDENCE:
            confidence = 'Unverified'
        findings.append({'type': node_type, 'label': label.strip()[:130],
                         'relation': relation.strip()[:130], 'sourceUrl': source_url,
                         'citation': citation[:600], 'notes': notes[:1000],
                         'externalId': external_id[:80], 'confidence': confidence})
    notice = raw.get('notice')
    if not isinstance(notice, str):
        notice = ''
    return {'transformId': manifest.id, 'provider': str(raw.get('provider') or manifest.name)[:100],
            'subject': subject, 'status': 'found' if findings else 'no_importable_findings',
            'findings': findings, 'findingCount': len(findings), 'reviewRequired': True,
            'followUpPreviews': follow_up_previews(manifest.id, findings),
            'graphModified': False, 'notice': notice[:800],
            'checkedAt': datetime.now(timezone.utc).isoformat(timespec='seconds')}


async def execute(transform_id: str, entity_type: str, label: str,
                  *, project_id: str, node_id: str, allow_paid: bool = False, external_id: str = '') -> dict:
    adapter = ADAPTERS.get(transform_id)
    if adapter is None:
        raise HTTPException(404, 'Unknown installed transform')
    manifest = adapter.manifest
    if entity_type not in manifest.input_types:
        raise HTTPException(422, 'This transform does not accept this entity type')
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 130 or any(ord(c) < 32 for c in label):
        raise HTTPException(422, 'Invalid entity label for provider lookup')
    # Preserve the existing provider availability contract before input eligibility:
    # an unconfigured provider reports 503 without reserving usage or calling it.
    enabled, configured, reason = availability(adapter)
    if not enabled:
        raise HTTPException(403, reason)
    if not configured:
        raise HTTPException(503, reason)
    # For an available provider, format and subtype validation remains mandatory.
    state, explanation = applicability(manifest, entity_type, label, external_id=external_id)
    # Country-scoped providers already resolve/validate country identifiers in
    # their adapters. Preserve the conservative catalogue status 'needs_review',
    # but permit a deliberately selected Place label to reach that provider.
    # Other needs_review and all invalid inputs must never reach a provider.
    country_review = (
        state == 'needs_review' and entity_type == 'Place' and
        transform_id in {
            'ucdp_one_sided_violence', 'ucdp_ged_country_events',
            'acled_violence_against_civilians', 'acled_country_events',
            'gtd_licensed_historical_archive', 'worldbank_structural_indicators',
            'hdx_humanitarian_needs', 'unhcr_refugee_population',
        }
    )
    if state != 'ready' and not country_review:
        raise HTTPException(422, 'Invalid transform input: ' + explanation)
    if manifest.cost == 'billable' and not allow_paid:
        raise HTTPException(422, 'Explicit confirmation is required for a billable transform')
    if allow_paid and manifest.cost not in {'billable', 'optional-paid'}:
        raise HTTPException(422, 'This transform does not support paid options')
    if allow_paid and os.getenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0') != '1':
        raise HTTPException(403, 'Billable provider lookups are disabled by the administrator')
    # Global daily accounting is committed before the provider operation, even
    # if the remote request subsequently fails or consumes credits.
    try:
        provider_usage.reserve(manifest.provider)
    except HTTPException as exc:
        outcome = 'atlas_quota_exhausted' if exc.status_code == 429 else 'atlas_accounting_unavailable'
        raise AttemptFailure(exc.status_code, outcome) from exc
    context = TransformContext(project_id=project_id, node_id=node_id,
                               entity_type=entity_type, allow_paid=allow_paid)
    value = label.strip()
    if transform_id == corporate_ownership.TRANSFORM_ID:
        value = corporate_ownership.input_lei(value, external_id)
    try:
        raw = await adapter.lookup(value, context=context)
        return normalize_result(manifest, raw, label.strip())
    except provider_usage.QuotaExhausted as exc:
        raise AttemptFailure(429, 'atlas_quota_exhausted') from exc
    except HTTPException as exc:
        if exc.status_code == 422:
            raise
        outcome = {429: 'provider_rate_limited', 504: 'provider_timeout'}.get(exc.status_code, 'provider_error')
        raise AttemptFailure(exc.status_code, outcome) from exc
    except TimeoutError as exc:
        raise AttemptFailure(504, 'provider_timeout') from exc
