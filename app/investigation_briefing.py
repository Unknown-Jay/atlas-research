"""Atlas v0.29.0 — deterministic, read-only investigation briefing.

Summarizes *saved* graph topology and evidence-review signals. These are
research leads, not factual conclusions, ownership claims, identity matches,
independent corroboration, or probabilistic confidence scores.
"""
from __future__ import annotations

from collections import defaultdict, deque

from .evidence_correlation import correlate

MAX_HUBS = 8
MAX_CONNECTORS = 12
MAX_REVIEWS = 8
MAX_GAPS = 14
MAX_EVIDENCE = 5


def _entity(node):
    return {'id': node.id, 'label': node.label, 'type': node.type}


def _evidence(edge):
    return {
        'id': edge.id, 'source': edge.source, 'target': edge.target,
        'label': edge.label, 'confidence': edge.confidence,
        'citation': edge.citation or '', 'url': edge.url or '',
        'provider': edge.provider or '', 'observedAt': edge.observed_at or '',
    }


def _sourced(edge):
    return bool((edge.citation or '').strip() or (edge.url or '').strip())


def _articulation_points(adj):
    """Iterative Tarjan DFS. No recursion-limit failures on long graph chains."""
    visited, low, parent, children, points = {}, {}, {}, defaultdict(int), set()
    clock = 0
    for root in sorted(adj):
        if root in visited:
            continue
        parent[root] = None
        visited[root] = low[root] = clock
        clock += 1
        stack = [(root, iter(sorted(adj[root])))]
        while stack:
            node, neighbors = stack[-1]
            nxt = next(neighbors, None)
            if nxt is None:
                stack.pop()
                p = parent[node]
                if p is None:
                    if children[node] > 1:
                        points.add(node)
                else:
                    low[p] = min(low[p], low[node])
                    if parent[p] is not None and low[node] >= visited[p]:
                        points.add(p)
                continue
            if nxt not in visited:
                parent[nxt] = node
                children[node] += 1
                visited[nxt] = low[nxt] = clock
                clock += 1
                stack.append((nxt, iter(sorted(adj[nxt]))))
            elif nxt != parent[node]:
                low[node] = min(low[node], visited[nxt])
    return points


def _components(adj):
    remaining = set(adj)
    components = []
    while remaining:
        start = min(remaining)
        remaining.remove(start)
        queue = deque([start])
        part = []
        while queue:
            node = queue.popleft()
            part.append(node)
            for nxt in sorted(adj[node] & remaining):
                remaining.remove(nxt)
                queue.append(nxt)
        components.append(sorted(part))
    return sorted(components, key=lambda part: (-len(part), part[0]))


def build_briefing(project):
    nodes = {node.id: node for node in project.nodes}
    adj = {nid: set() for nid in nodes}
    incident = defaultdict(list)
    valid_edges = []
    for edge in project.edges:
        if edge.source not in nodes or edge.target not in nodes:
            continue
        valid_edges.append(edge)
        incident[edge.source].append(edge)
        if edge.target != edge.source:
            incident[edge.target].append(edge)
            adj[edge.source].add(edge.target)
            adj[edge.target].add(edge.source)
    for edges in incident.values():
        edges.sort(key=lambda edge: edge.id)

    def cited_edges(node_id):
        return [_evidence(e) for e in incident[node_id][:MAX_EVIDENCE]]

    def local_sourced(node_id):
        return sum(_sourced(edge) for edge in incident[node_id])

    def peripheral_count(node_id):
        return sum(len(adj[neighbor]) == 1 for neighbor in adj[node_id])

    comps = _components(adj)
    hub_candidates = sorted(
        (nid for nid in nodes if len(adj[nid]) >= 2),
        key=lambda nid: (-peripheral_count(nid), -len(adj[nid]), nid),
    )
    hubs = []
    for nid in hub_candidates:
        if len(hubs) >= MAX_HUBS:
            break
        # Prevent many near-identical hubs from dominating the briefing.
        # Directly linked hubs with distinct neighborhoods remain separate.
        if any(len(adj[nid] & adj[h]) >= 3 and
               len(adj[nid] & adj[h]) * 5 >= 4 * min(len(adj[nid]), len(adj[h]))
               for h in hubs):
            continue
        hubs.append(nid)
    hub_rows = [
        {'entity': _entity(nodes[nid]), 'distinctNeighbors': len(adj[nid]),
         'peripheralNeighbors': peripheral_count(nid),
         'savedRelationships': len(incident[nid]),
         'sourceReferencedRelationships': local_sourced(nid),
         'evidence': cited_edges(nid)} for nid in hubs
    ]

    articulation = _articulation_points(adj)
    # A two-link connector can matter more than a thirty-link hub.
    connector_ids = sorted(articulation,
                           key=lambda nid: (len(adj[nid]) > 4, len(adj[nid]), nid))[:MAX_CONNECTORS]
    connectors = [
        {'entity': _entity(nodes[nid]), 'distinctNeighbors': len(adj[nid]),
         'sourceReferencedRelationships': local_sourced(nid),
         'savedRelationships': len(incident[nid]),
         'evidence': cited_edges(nid),
         'reason': 'Removing this node would split an existing connected component.'}
        for nid in connector_ids
    ]

    correlated = correlate(project)
    significant = [row for row in correlated['groups'] if any(
        signal in row['signals'] for signal in
        ('explicit_claim_tension', 'multiple_publisher_domains', 'reused_reference'))]
    reviews = [
        {'source': row['source'], 'target': row['target'], 'predicate': row['predicate'],
         'signals': row['signals'], 'assertionCount': row['assertionCount'],
         'publisherDomainCount': row['publisherDomainCount'],
         'evidence': [{**a, 'source': row['source']['id'], 'target': row['target']['id']}
                      for a in row['assertions'][:MAX_EVIDENCE]]}
        for row in significant[:MAX_REVIEWS]
    ]

    gaps = []
    total_gaps = 0

    def gap(code, title, explanation, entity_id='', edge_ids=None):
        nonlocal total_gaps
        total_gaps += 1
        if len(gaps) < MAX_GAPS:
            gaps.append({'code': code, 'title': title, 'explanation': explanation,
                         'entityId': entity_id, 'edgeIds': (edge_ids or [])[:MAX_EVIDENCE]})

    conflicts = [row for row in significant if row['potentialConflict']]
    for row in conflicts[:4]:
        gap('review_conflicting_claims', 'Review opposing saved claims',
            'Check source context, dates, and the exact meaning of each assertion before drawing conclusions.',
            row['source']['id'], [a['id'] for a in row['assertions']])
    unsourced = [edge for edge in sorted(valid_edges, key=lambda e: e.id) if not _sourced(edge)]
    if unsourced:
        gap('missing_relationship_sources', 'Find original relationship evidence',
            f'{len(unsourced)} saved relationships lack a citation or source URL. Prioritize primary records.',
            edge_ids=[edge.id for edge in unsourced])
    for nid in connector_ids:
        if not incident[nid] or all(_sourced(e) for e in incident[nid]):
            continue
        gap('connector_evidence', f'Check evidence around {nodes[nid].label}',
            'A structural connector has one or more relationships without a source reference. Verify the links before interpreting its position.',
            nid, [e.id for e in incident[nid] if not _sourced(e)])
        if len(gaps) >= MAX_GAPS:
            break
    if len(comps) > 1:
        gap('disconnected_components', 'Review separated network components',
            f'The saved graph has {len(comps)} disconnected components. Separation is not evidence that a relationship exists; investigate only when a source suggests one.')
    for nid in hubs:
        if not incident[nid]:
            continue
        if local_sourced(nid) * 2 < len(incident[nid]):
            gap('hub_evidence', f'Review source coverage for {nodes[nid].label}',
                'Fewer than half this hub’s saved relationship records have a citation or source URL.',
                nid, [e.id for e in incident[nid] if not _sourced(e)])
    if not valid_edges:
        gap('no_relationship_evidence', 'Add evidenced relationships before analysis',
            'This investigation has no saved relationships to examine.')

    return {
        'projectId': project.id, 'version': project.version,
        'summary': {
            'entities': len(nodes), 'relationships': len(valid_edges),
            'sourceReferencedRelationships': sum(_sourced(e) for e in valid_edges),
            'components': len(comps),
            'largestComponent': len(comps[0]) if comps else 0,
            'structuralConnectors': len(articulation),
            'evidenceReviewGroups': correlated['summary']['reviewGroups'],
            'explicitClaimTensions': correlated['summary']['signals'].get('explicit_claim_tension', 0),
        },
        'hubs': hub_rows, 'connectors': connectors, 'evidenceReviews': reviews,
        'researchGaps': gaps,
        'truncated': {'hubs': len(hub_candidates) > len(hub_rows),
                      'connectors': len(articulation) > len(connectors),
                      'evidenceReviews': len(significant) > len(reviews),
                      'researchGaps': total_gaps > len(gaps)},
        'methodology': (
            'Read-only heuristic briefing of saved graph records. Hubs are selected by '
            'peripheral neighbors and distinct links; connectors are articulation points '
            'in an undirected view of the saved graph. Evidence IDs retain original '
            'relationship direction. A citation is not verification, different '
            'publisher domains are not independent corroboration, and graph topology '
            'does not prove shared identity, ownership, wrongdoing or attribution. '
            'Research gaps are suggestions, not findings. No external lookup or AI call occurs.'
        ),
    }
