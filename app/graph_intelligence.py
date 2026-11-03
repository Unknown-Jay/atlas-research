"""Bounded, deterministic, read-only analysis of an Atlas investigation.

Relationships are traversed as undirected for discovery only. Their original
source/target direction and citations remain present in returned evidence.
Structural overlap is never treated as proof of ownership or shared identity.
"""
from collections import Counter, defaultdict, deque
from itertools import combinations
from heapq import heappush, heappop

from fastapi import HTTPException

MAX_CORRELATIONS = 40
MAX_SHARED_RESULTS = 40
MAX_PATH_HOPS = 12
MAX_CANDIDATE_PAIRS = 25000
MAX_HUB_NEIGHBORS = 180


def _node(node):
    return {"id": node.id, "label": node.label, "type": node.type}


def _edge(edge):
    return {
        "id": edge.id, "source": edge.source, "target": edge.target,
        "label": edge.label, "confidence": edge.confidence,
        "citation": edge.citation or "", "url": edge.url or "",
        "provider": edge.provider or "", "observedAt": edge.observed_at or "",
    }


def _sourced(edge):
    return bool((edge.citation or "").strip() or (edge.url or "").strip())


def _documented(edge):
    # A confidence label alone is insufficient evidence.
    return edge.confidence == "Documented" and _sourced(edge)


def _edge_rank(edge):
    return (_documented(edge), _sourced(edge),
            {"Documented": 3, "Probable": 2, "Unverified": 1}.get(edge.confidence, 0), edge.id)


class GraphIndex:
    def __init__(self, project, documented_only=False):
        self.project = project
        self.nodes = {n.id: n for n in project.nodes}
        self.adj = {nid: set() for nid in self.nodes}
        self.between = defaultdict(list)
        self.edges = []
        for e in project.edges:
            if e.source not in self.nodes or e.target not in self.nodes:
                continue
            if documented_only and not _documented(e):
                continue
            self.edges.append(e)
            if e.source == e.target:
                continue  # self-links don't contribute to paths or connectivity
            self.adj[e.source].add(e.target)
            self.adj[e.target].add(e.source)
            self.between[frozenset((e.source, e.target))].append(e)
        for group in self.between.values():
            group.sort(key=_edge_rank, reverse=True)

    def best(self, left, right):
        return self.between[frozenset((left, right))][0]

    def node(self, nid):
        if nid not in self.nodes:
            raise HTTPException(404, "Entity not found in this investigation")
        return _node(self.nodes[nid])

    def components(self):
        seen = set()
        out = []
        for seed in sorted(self.nodes):
            if seed in seen:
                continue
            q = [seed]
            seen.add(seed)
            for cur in q:
                for target in sorted(self.adj[cur]):
                    if target not in seen:
                        seen.add(target)
                        q.append(target)
            out.append(sorted(q))
        return sorted(out, key=lambda c: (-len(c), c[0]))

    def clusters(self):
        """Deterministic asynchronous label propagation, not identity grouping.

        Connected components stay separate. Labels are biased to the current
        label on ties, so stable singleton communities are possible.
        """
        labels = {nid: nid for nid in self.nodes}
        order = sorted(self.nodes, key=lambda nid: (-len(self.adj[nid]), nid))
        for _ in range(20):
            changed = False
            for nid in order:
                if not self.adj[nid]:
                    continue
                counts = Counter(labels[n] for n in self.adj[nid])
                high = max(counts.values())
                choices = {lab for lab, count in counts.items() if count == high}
                chosen = labels[nid] if labels[nid] in choices else sorted(choices)[0]
                if chosen != labels[nid]:
                    labels[nid] = chosen
                    changed = True
            if not changed:
                break
        groups = defaultdict(list)
        for nid, lab in labels.items():
            groups[lab].append(nid)
        return sorted((sorted(ns) for ns in groups.values()), key=lambda c: (-len(c), c[0]))

    def shortest_path(self, start, end, max_hops=MAX_PATH_HOPS):
        self.node(start)
        self.node(end)
        # Minimize hop count first; among equal-length paths prefer more
        # source-backed documented edges, then more source-backed edges.
        first = (0, 0, 0, (start,))
        best = {start: first}
        queue = [(first, start)]
        while queue:
            cost, cur = heappop(queue)
            if cost != best[cur]:
                continue
            if cur == end:
                break
            hops, not_documented, not_sourced, path = cost
            if hops >= max_hops:
                continue
            for nxt in sorted(self.adj[cur]):
                edge = self.best(cur, nxt)
                candidate = (hops+1, not_documented + int(not _documented(edge)),
                             not_sourced + int(not _sourced(edge)), path + (nxt,))
                if nxt not in best or candidate < best[nxt]:
                    best[nxt] = candidate
                    heappush(queue, (candidate, nxt))
        if end not in best:
            return {"found": False, "hops": None, "nodes": [], "steps": [],
                    "notice": "No path found within the selected evidence filter and hop limit."}
        ids = best[end][3]
        steps = [_edge(self.best(a, b)) for a, b in zip(ids, ids[1:])]
        return {"found": True, "hops": len(ids)-1,
                "nodes": [self.node(nid) for nid in ids], "steps": steps,
                "notice": "Graph traversal is undirected; edge records preserve their original direction. A path does not establish attribution."}

    def shared_with(self, focus):
        self.node(focus)
        results = []
        direct = self.adj[focus]
        for nid in sorted(self.nodes):
            if nid == focus:
                continue
            shared = sorted(direct.intersection(self.adj[nid]))
            if not shared:
                continue
            via = []
            for middle in shared[:12]:
                a, b = self.best(focus, middle), self.best(nid, middle)
                via.append({"entity": self.node(middle), "evidence": [_edge(a), _edge(b)],
                            "bothSourced": _sourced(a) and _sourced(b),
                            "bothDocumented": _documented(a) and _documented(b)})
            results.append({"entity": self.node(nid), "sharedCount": len(shared),
                            "sharedNeighbors": via, "directlyConnected": nid in direct,
                            "fullySourcedPaths": sum(1 for k in shared if _sourced(self.best(focus,k)) and _sourced(self.best(nid,k)))})
        results.sort(key=lambda row: (-row["sharedCount"], -row["fullySourcedPaths"], row["entity"]["id"]))
        return results[:MAX_SHARED_RESULTS]

    def correlations(self):
        # Candidate pairs sharing at least one neighbor (two-hop overlaps).
        overlaps = defaultdict(list)
        capped = False
        for middle in sorted(self.nodes):
            others = sorted(self.adj[middle])
            if len(others) > MAX_HUB_NEIGHBORS:
                capped = True
                continue  # Very broad infrastructure is poor attribution evidence.
            for left, right in combinations(others, 2):
                if right in self.adj[left]:
                    continue  # Already directly related; do not suggest another direct link.
                key = (left, right)
                if key not in overlaps and len(overlaps) >= MAX_CANDIDATE_PAIRS:
                    capped = True
                    continue
                overlaps[key].append(middle)
        scored = []
        for (left, right), shared in overlaps.items():
            if len(shared) < 1:
                continue
            sourced = sum(_sourced(self.best(left, m)) and _sourced(self.best(right, m)) for m in shared)
            documented = sum(_documented(self.best(left, m)) and _documented(self.best(right, m)) for m in shared)
            scored.append((left, right, shared, sourced, documented))
        scored.sort(key=lambda r: (-r[4], -r[3], -len(r[2]), r[0], r[1]))
        suggestions = []
        for left, right, shared, sourced, documented in scored[:MAX_CORRELATIONS]:
            evidence = []
            for middle in shared[:8]:
                evidence.append({"entity": self.node(middle),
                                 "edges": [_edge(self.best(left, middle)), _edge(self.best(right, middle))]})
            suggestions.append({"left": self.node(left), "right": self.node(right),
                                "sharedCount": len(shared), "fullySourcedPaths": sourced,
                                "documentedPaths": documented, "via": evidence,
                                "findingType": "shared_neighbor_lead",
                                "reviewStatus": "research_lead_only",
                                "notice": "Structural overlap only. Do not infer identity, ownership, control or wrongdoing."})
        return suggestions, capped


def intelligence_overview(project):
    idx = GraphIndex(project)
    components = idx.components()
    clusters = idx.clusters()
    suggestions, capped = idx.correlations()
    top = sorted(idx.nodes, key=lambda nid: (-len(idx.adj[nid]), nid))[:15]
    return {
        "projectId": project.id, "version": project.version,
        "summary": {"entities": len(idx.nodes), "relationships": len(project.edges),
                    "connectedComponents": len(components), "structuralClusters": len(clusters),
                    "isolatedEntities": sum(not adj for adj in idx.adj.values()),
                    "candidatePairs": len(suggestions)},
        "topConnected": [{"entity": idx.node(nid), "distinctNeighbors": len(idx.adj[nid])} for nid in top],
        "components": [{"id": f"component-{i+1}", "size": len(ids), "nodeIds": ids,
                        "preview": [idx.node(n) for n in ids[:6]]} for i, ids in enumerate(components[:30])],
        "clusters": [{"id": f"cluster-{i+1}", "size": len(ids), "nodeIds": ids,
                      "preview": [idx.node(n) for n in ids[:6]]} for i, ids in enumerate(clusters[:30])],
        "candidates": suggestions,
        "truncated": capped or len(components) > 30 or len(clusters) > 30,
        "methodology": "Read-only graph topology: undirected paths, shared neighbors, connected components and deterministic label-propagation clusters. These are mathematical relationships, NOT proof of shared identity, ownership, affiliation, or wrongdoing. Evidence is copied from original edge records; confidence labels are not probabilities. Some dense hubs are excluded from candidate generation.",
    }


def intelligence_path(project, start, end, documented_only=False, max_hops=MAX_PATH_HOPS):
    return GraphIndex(project, documented_only).shortest_path(start, end, max_hops)


def intelligence_shared(project, focus, documented_only=False):
    idx = GraphIndex(project, documented_only)
    return {"entity": idx.node(focus), "matches": idx.shared_with(focus),
            "documentedOnly": documented_only,
            "notice": "Shared neighbors are investigation leads, not identity matches or attribution."}
