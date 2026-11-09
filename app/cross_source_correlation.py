"""v0.34.5: reproducible, read-only cross-provider review of *saved* graph assertions.

This does not fetch providers, import unsaved Transform Hub results, update evidence,
merge entities, or score a claim as true. Different providers and publishers can
reuse the same upstream data; apparent corroboration is only a review lead.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256
import json
from urllib.parse import urlsplit, urlunsplit

MAX_GRAPH_EDGES = 5000
MAX_PROFILES = 120
MAX_ASSERTIONS = 12
MAX_PROVIDERS = 16
MAX_REFERENCE = 500

# Keep identical to the pre-existing explicit negation semantics in
# evidence_correlation; unknown predicates are grouped only by exact label.
CLAIMS = {
    'owns': ('ownership', 'affirmed'), 'does not own': ('ownership', 'denied'),
    'controls': ('control', 'affirmed'), 'does not control': ('control', 'denied'),
    'operates': ('operation', 'affirmed'), 'does not operate': ('operation', 'denied'),
    'hosts': ('hosting', 'affirmed'), 'does not host': ('hosting', 'denied'),
    'associated with': ('association', 'affirmed'),
    'not associated with': ('association', 'denied'),
    'connected to': ('connection', 'affirmed'),
    'not connected to': ('connection', 'denied'),
}


def _clean(value: object, limit: int = 150) -> str:
    return ' '.join(str(value or '').split())[:limit]


def _predicate(label: object) -> tuple[str, str]:
    normalized = _clean(label).casefold()
    return CLAIMS.get(normalized, ('literal:' + normalized, 'unspecified'))


def _reference(url: object, citation: object) -> tuple[str, str, str]:
    """Canonical source identity and display URL, but never trust an arbitrary URL."""
    if isinstance(url, str) and 0 < len(url) <= 1000 and not any(ord(c) < 32 for c in url):
        try:
            parsed = urlsplit(url)
            if (parsed.scheme.lower() in ('http', 'https') and parsed.hostname
                    and not parsed.username and not parsed.password
                    and not any(ord(c) < 32 for c in parsed.netloc)):
                host = parsed.hostname.casefold()
                # Preserve port and query; a different record ID can be in a URL query.
                port = f':{parsed.port}' if parsed.port is not None else ''
                path = parsed.path or '/'
                canonical = urlunsplit((parsed.scheme.lower(), host + port, path,
                                        parsed.query, ''))
                return 'url:' + canonical, host, canonical[:MAX_REFERENCE]
        except (ValueError, TypeError):
            pass
    text = _clean(citation, MAX_REFERENCE).casefold()
    return ('citation:' + text, '', '') if text else ('', '', '')


_PROVIDER_FAMILIES = {
    'shodan internetdb': 'shodan', 'shodan host intelligence': 'shodan',
    'shodan_internetdb': 'shodan', 'shodan_host': 'shodan',
    'censys platform': 'censys', 'censys platform host intelligence': 'censys',
    'censys_host': 'censys', 'censys_certificate': 'censys',
    'urlscan.io': 'urlscan', 'virustotal ip historical tls certificates': 'virustotal',
    'greynoise community': 'greynoise', 'ripe stat': 'ripestat',
    'alienvault otx': 'otx', 'securitytrails historical a records': 'securitytrails',
    'securitytrails historical aaaa records': 'securitytrails',
    'securitytrails historical mx records': 'securitytrails',
    'securitytrails historical ns records': 'securitytrails',
}


def _provider(value: object) -> str:
    name = _clean(value, 90).casefold()
    return _PROVIDER_FAMILIES.get(name, name)


def analyze(project) -> dict:
    """Summarize claims from saved edges only, by exact project node IDs.

    The endpoint already performs project authorization; this function must be
    pure and independent of DB sessions, HTTP clients, and mutable globals.
    """
    nodes = {node.id: node for node in project.nodes[:2000]}
    buckets = defaultdict(list)
    total_edges = len(project.edges)
    scanned = 0
    for edge in project.edges[:MAX_GRAPH_EDGES]:
        if edge.source not in nodes or edge.target not in nodes:
            continue
        scanned += 1
        predicate, polarity = _predicate(edge.label)
        # The direction is NEVER normalized or reversed; relationships in the
        # opposite direction cannot corroborate a claim.
        key = (edge.source, edge.target, predicate)
        reference, publisher, display_url = _reference(edge.url, edge.citation)
        buckets[key].append((edge, polarity, reference, publisher, display_url,
                             _provider(edge.provider)))

    profiles = []
    for (src, dst, predicate), rows in buckets.items():
        rows.sort(key=lambda row: str(row[0].id))
        providers = sorted({row[5] for row in rows if row[5]})
        references = Counter(row[2] for row in rows if row[2])
        publishers = sorted({row[3] for row in rows if row[3]})
        polarities = {row[1] for row in rows if row[1] != 'unspecified'}
        tension = polarities == {'affirmed', 'denied'}
        missing = sum(not row[2] for row in rows)
        repeated = sum(c - 1 for c in references.values())
        signals = []
        if tension:
            signals.append('explicit_claim_tension')
        if len(providers) > 1:
            signals.append('multiple_provider_reports')
        if len(publishers) > 1:
            signals.append('multiple_publisher_domains')
        if repeated:
            signals.append('reused_reference')
        if missing:
            signals.append('missing_reference')
        if not signals:
            signals.append('single_source_review')
        profiles.append({
            'source': {'id': src, 'type': nodes[src].type, 'label': _clean(nodes[src].label)},
            'target': {'id': dst, 'type': nodes[dst].type, 'label': _clean(nodes[dst].label)},
            'predicate': predicate, 'assertionCount': len(rows),
            'providerCount': len(providers), 'providers': providers[:MAX_PROVIDERS],
            'providersTruncated': len(providers) > MAX_PROVIDERS,
            'publisherDomainCount': len(publishers),
            'referenceCount': len(references),
            'reusedReferenceCount': repeated, 'missingReferenceCount': missing,
            'potentialClaimTension': tension, 'signals': signals,
            'assertions': [
                {'id': _clean(edge.id, 100), 'label': _clean(edge.label, 130),
                 'provider': _clean(edge.provider, 90),
                 'sourceUrl': display_url, 'citation': _clean(edge.citation, 500),
                 'confidence': _clean(edge.confidence, 40),
                 'observedAt': _clean(edge.observed_at, 48),
                 'polarity': polarity}
                for edge, polarity, _, _, display_url, _ in rows[:MAX_ASSERTIONS]
            ],
            'assertionsTruncated': len(rows) > MAX_ASSERTIONS,
            'reviewRequired': True,
        })

    profiles.sort(key=lambda row: (
        0 if row['potentialClaimTension'] else 1,
        0 if row['providerCount'] > 1 else 1,
        0 if 'reused_reference' in row['signals'] else 1,
        -row['assertionCount'], row['source']['id'], row['target']['id'], row['predicate']))
    # Only a reproducibility marker, NOT a verified evidence seal. It covers
    # graph-derived preview data and never includes secrets or current time.
    digest_input = [
        (src, dst, predicate,
         [(str(edge.id), _clean(edge.label, 130), _clean(edge.provider, 90),
           reference, _clean(edge.citation, 500), _clean(edge.observed_at, 48),
           _clean(edge.confidence, 40))
          for edge, _, reference, _, _, _ in sorted(rows, key=lambda r: str(r[0].id))])
        for (src, dst, predicate), rows in sorted(buckets.items())
    ]
    digest = sha256(json.dumps(digest_input, sort_keys=True, separators=(',', ':'),
                               ensure_ascii=False).encode('utf-8')).hexdigest()
    return {
        'version': 1, 'projectId': project.id, 'projectVersion': project.version,
        'summary': {
            'savedAssertionsExamined': scanned,
            'relationshipProfiles': len(profiles),
            'multiProviderProfiles': sum(p['providerCount'] > 1 for p in profiles),
            'potentialClaimTensions': sum(p['potentialClaimTension'] for p in profiles),
            'reusedReferenceProfiles': sum(p['reusedReferenceCount'] > 0 for p in profiles),
        },
        'profiles': profiles[:MAX_PROFILES],
        'truncated': len(profiles) > MAX_PROFILES or total_edges > MAX_GRAPH_EDGES,
        'previewSha256': digest,
        'methodology': (
            'Read-only correlation of SAVED graph relationship evidence, grouped by exact '
            'directed node IDs and explicit predicate. Provider labels and publisher domains '
            'are diversity indicators, not independent-source verification. Reused URLs or '
            'citations may reflect copied or syndicated reporting. Missing references are '
            'flagged; unimported provider lookups are NOT included. Different timestamps, '
            'definitions and scopes can explain tensions. No confidence scoring, entity '
            'matching, sanctions determination, factual verification or graph write occurs.'
        ),
    }
