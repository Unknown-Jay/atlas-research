"""v0.29.5: explicit, read-only comparison of two saved investigations.

This is NOT identity resolution. A shared IP can belong to unrelated users; a
shared handle/name is weaker still. The API deliberately returns only bounded
per-entity evidence from the two named projects. Atlas currently has a single-
operator access token, not per-user project authorization.
"""
from __future__ import annotations

import ipaddress
import re
from collections import defaultdict
from itertools import islice

from pydantic import BaseModel, Field


MAX_MATCHES = 150


class ComparisonRequest(BaseModel):
    targetProjectId: str = Field(min_length=1, max_length=36)
    includeHandleCandidates: bool = False
    limit: int = Field(default=75, ge=1, le=MAX_MATCHES)


def _indicator(node, include_handles=False):
    kind = node.type
    label = node.label.strip()
    external_id = (node.external_id or '').strip().upper()
    # Q identifiers are explicit Wikidata IDs; do not match opaque/free-form IDs.
    if re.fullmatch(r'Q[1-9]\d{0,11}', external_id):
        return ('wikidata', external_id, 'Same explicit Wikidata identifier', 'shared_identifier')
    if kind == 'Domain':
        try:
            domain = label.rstrip('.').encode('idna').decode('ascii').lower()
        except UnicodeError:
            return None
        parts = domain.split('.')
        if (len(domain) > 253 or len(parts) < 2 or
            any(not 1 <= len(part) <= 63 or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?', part)
                for part in parts) or
            (not parts[-1].startswith('xn--') and not re.fullmatch(r'[a-z]{2,63}', parts[-1]))):
            return None
        return ('domain', domain, 'Same canonical domain name', 'shared_indicator')
    if kind == 'IP Address':
        try:
            ip = ipaddress.ip_address(label)
        except ValueError:
            return None
        # Public infrastructure comparison, not private-network address reuse.
        if not ip.is_global:
            return None
        return ('ip', ip.compressed, 'Same public IP address', 'shared_indicator')
    if include_handles and kind == 'Username':
        username = label.lstrip('@').lower()
        if re.fullmatch(r'[a-z0-9_][a-z0-9_.-]{1,62}', username):
            return ('handle', username, 'Same username text, platform unverified', 'review_candidate')
    return None


def _project_info(project):
    return {'id': project.id, 'title': project.title, 'version': project.version,
            'entityCount': len(project.nodes), 'relationshipCount': len(project.edges)}


def _edge_refs(project):
    refs = defaultdict(list)
    for edge in sorted(project.edges, key=lambda e: (e.ordinal, e.id)):
        for entity_id in {edge.source, edge.target}:
            refs[entity_id].append(edge)
    return refs


def _node_data(node, edges):
    # Bound contextual assertions and keep source metadata explicit. An edge
    # citation is an analyst-entered record, not independent verification.
    return {'id': node.id, 'type': node.type, 'label': node.label,
            'citation': node.citation or '', 'sourceUrl': node.url or '',
            'relatedRelationshipCount': len(edges),
            'relationshipEvidence': [
                {'id': e.id, 'label': e.label, 'confidence': e.confidence,
                 'citation': e.citation or '', 'sourceUrl': e.url or '',
                 'observedAt': e.observed_at or ''}
                for e in edges[:3]]}


def compare_projects(source, target, *, include_handles=False, limit=75):
    """Return deterministic potential overlaps without mutating either project.

    Counts include every pair in each exact key group; rows are bounded. No
    fuzzy labels, person names, cross-project edge creation, or network calls.
    """
    keys = (lambda p: sorted(p.nodes, key=lambda n: (n.ordinal, n.id)))
    source_groups, target_groups = defaultdict(list), defaultdict(list)
    for project, groups in ((source, source_groups), (target, target_groups)):
        for node in keys(project):
            found = _indicator(node, include_handles)
            if found:
                groups[found[:2]].append((node, found[2], found[3]))

    common = sorted(source_groups.keys() & target_groups.keys())
    pair_count = sum(len(source_groups[k]) * len(target_groups[k]) for k in common)
    candidate_count = sum(len(source_groups[k]) * len(target_groups[k]) for k in common if k[0] == 'handle')
    source_edges, target_edges = _edge_refs(source), _edge_refs(target)
    rows = []
    for key in common:
        if len(rows) >= limit:
            break
        for left, meaning, signal in source_groups[key]:
            if len(rows) >= limit:
                break
            for right, _, _ in islice(target_groups[key], limit - len(rows)):
                rows.append({'kind': key[0], 'canonicalValue': key[1],
                             'matchBasis': meaning, 'signal': signal,
                             'source': _node_data(left, source_edges[left.id]),
                             'target': _node_data(right, target_edges[right.id])})
    return {
        'sourceProject': _project_info(source), 'targetProject': _project_info(target),
        'summary': {'overlappingIndicators': len(common), 'totalEntityPairs': pair_count,
                    'sharedIdentifierPairs': pair_count - candidate_count,
                    'handleCandidatePairs': candidate_count,
                    'shown': len(rows), 'truncated': pair_count > len(rows)},
        'matches': rows, 'scope': {'includeHandleCandidates': bool(include_handles), 'limit': limit},
        'methodology': (
            'Explicit analyst-initiated comparison of two saved projects. Only exact, normalized '
            'public domain names, globally routable IP addresses, and matching Wikidata Q IDs '
            'are treated as shared identifiers. Optional matching username text is only a review '
            'candidate; the service/platform and account operator are not verified. Repeated '
            'indicators, shared hosting, and graph associations are not proof of common ownership, '
            'identity, control, or misconduct. Source fields reflect saved analyst assertions, not '
            'independent validation. Atlas uses one operator access token, not per-project RBAC. '
            'This comparison is read-only and does not search other projects automatically.'),
    }
