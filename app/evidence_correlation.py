"""v0.28.5: read-only correlation of SAVED relationship evidence.

This is a provenance/navigation aid, not a claim verifier, identity matcher,
probability, or independent-source validator. No external requests or writes.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from urllib.parse import urlsplit, urlunsplit

from . import cross_source_correlation

MAX_DISPLAY_GROUPS = 80
MAX_DISPLAY_ASSERTIONS = 16

# Negation is considered ONLY for these explicit, directional predicates.
# Implicit antonyms or differing confidence grades never become conflicts.
CLAIM_LABELS = {
    'owns': ('ownership', 'affirmed'),
    'does not own': ('ownership', 'denied'),
    'controls': ('control', 'affirmed'),
    'does not control': ('control', 'denied'),
    'operates': ('operation', 'affirmed'),
    'does not operate': ('operation', 'denied'),
    'hosts': ('hosting', 'affirmed'),
    'does not host': ('hosting', 'denied'),
    'associated with': ('association', 'affirmed'),
    'not associated with': ('association', 'denied'),
    'connected to': ('connection', 'affirmed'),
    'not connected to': ('connection', 'denied'),
}


def _clean(value):
    return ' '.join(str(value or '').casefold().split())


def _reference(edge):
    """A reference is an actual URL or citation, never a bare provider label."""
    url = (edge.url or '').strip()
    if url:
        try:
            parsed = urlsplit(url)
            if parsed.scheme.lower() in ('http', 'https') and parsed.hostname:
                # Normalize hosts/fragments; preserve path AND query since distinct
                # URL queries can represent distinct records.
                host = parsed.hostname.casefold()
                port = f':{parsed.port}' if parsed.port else ''
                normalized = urlunsplit((parsed.scheme.lower(), host + port,
                                         parsed.path or '/', parsed.query, ''))
                return 'url:' + normalized, host
        except ValueError:
            pass
    citation = _clean(edge.citation)
    return ('citation:' + citation, '') if citation else ('', '')


def _group_key(edge):
    normalized = _clean(edge.label)
    if normalized in CLAIM_LABELS:
        predicate, polarity = CLAIM_LABELS[normalized]
        return (edge.source, edge.target, predicate), predicate, polarity
    return (edge.source, edge.target, 'literal:' + normalized), edge.label, 'unspecified'


def correlate(project):
    """Conservatively surface provenance breadth and explicit conflicting claims."""
    node_labels = {n.id: {'id': n.id, 'label': n.label, 'type': n.type}
                   for n in project.nodes}
    groups = defaultdict(list)
    for edge in project.edges:
        key, predicate, polarity = _group_key(edge)
        reference, host = _reference(edge)
        groups[key].append((edge, predicate, polarity, reference, host))

    results = []
    totals = Counter()
    for (src, dst, _), entries in groups.items():
        entries.sort(key=lambda row: row[0].id)
        references = [ref for _, _, _, ref, _ in entries if ref]
        ref_counts = Counter(references)
        # Different domains are a *lead* to separate publishers. Syndication
        # and common upstream feeds can still make them dependent.
        hosts = {host for _, _, _, _, host in entries if host}
        polarities = {pol for _, _, pol, _, _ in entries if pol != 'unspecified'}
        conflict = 'affirmed' in polarities and 'denied' in polarities
        repeated = any(count > 1 for count in ref_counts.values())
        multi_publisher = len(hosts) > 1
        unsupported = sum(not ref for _, _, _, ref, _ in entries)
        signals = []
        if conflict:
            signals.append('explicit_claim_tension')
        if multi_publisher:
            signals.append('multiple_publisher_domains')
        if repeated:
            signals.append('reused_reference')
        if unsupported:
            signals.append('missing_reference')
        if len(entries) > 1 and not signals:
            signals.append('multiple_records_single_publisher')
        if not signals:
            signals.append('single_reference')
        for signal in signals:
            totals[signal] += 1
        if signals == ['single_reference']:
            continue  # Keep the workbench focused on review-worthy groups.
        results.append({
            'source': node_labels.get(src, {'id': src, 'label': src, 'type': ''}),
            'target': node_labels.get(dst, {'id': dst, 'label': dst, 'type': ''}),
            'predicate': entries[0][1], 'signals': signals,
            'potentialConflict': conflict,
            'assertionCount': len(entries),
            'distinctReferenceCount': len(ref_counts),
            'publisherDomainCount': len(hosts),
            'reusedReferenceCount': sum(count - 1 for count in ref_counts.values()),
            'missingReferenceCount': unsupported,
            'assertions': [
                {'id': edge.id, 'label': edge.label, 'confidence': edge.confidence,
                 'citation': edge.citation or '', 'url': edge.url or '',
                 'provider': edge.provider or '', 'observedAt': edge.observed_at or '',
                 'notes': edge.notes or '', 'polarity': pol,
                 'hasReference': bool(ref)}
                for edge, _, pol, ref, _ in entries[:MAX_DISPLAY_ASSERTIONS]
            ],
            'assertionsTruncated': len(entries) > MAX_DISPLAY_ASSERTIONS,
        })

    def rank(row):
        flags = row['signals']
        return (0 if row['potentialConflict'] else 1,
                0 if 'multiple_publisher_domains' in flags else 1,
                0 if 'reused_reference' in flags else 1,
                -row['assertionCount'], row['source']['id'], row['target']['id'],
                str(row['predicate']))
    results.sort(key=rank)
    return {
        'projectId': project.id, 'version': project.version,
        'summary': {
            'relationships': len(project.edges), 'relationshipGroups': len(groups),
            'reviewGroups': len(results), 'signals': dict(sorted(totals.items())),
        },
        'groups': results[:MAX_DISPLAY_GROUPS],
        'truncated': len(results) > MAX_DISPLAY_GROUPS,
        'sourceIntelligence': cross_source_correlation.analyze(project),
        'methodology': (
            'Read-only grouping by directed source, target and exact predicate. '
            'Only a small allowlist of explicit positive/negative predicates can flag '
            'possible tension; dates, scope and source claims still need human review. '
            'Different publisher domains are not proof of independent corroboration; '
            'repeated URLs or citations can be copied reporting. No identity, ownership, '
            'attribution or statistical confidence is inferred.'
        ),
    }
