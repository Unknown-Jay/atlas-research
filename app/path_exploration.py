"""Bounded, evidence-preserving exploration of alternative paths in one case.

Yen's loopless K-shortest-path algorithm with a deterministic shortest-path
subroutine. Edges can be traversed undirected for discovery, or in their stored
direction; source/citation metadata is never inferred or altered.
"""
from collections import defaultdict
from heapq import heappush, heappop

from fastapi import HTTPException

from .graph_intelligence import _documented, _edge, _edge_rank, _node, _sourced

MAX_PATHS = 5
MAX_HOPS = 12
MAX_EXCLUSIONS = 50
MAX_EXPANSIONS = 50000


class SearchBudgetExceeded(Exception):
    """Explicitly distinguish an incomplete search from 'no path'."""


class PathExplorer:
    def __init__(self, project, *, evidence='all', direction='undirected'):
        self.project = project
        self.nodes = {n.id: n for n in project.nodes}
        self.direction = direction
        self.adj = {nid: set() for nid in self.nodes}
        parallel = defaultdict(list)
        for e in project.edges:
            if e.source == e.target or e.source not in self.nodes or e.target not in self.nodes:
                continue
            if evidence == 'documented' and not _documented(e):
                continue
            if evidence == 'sourced' and not _sourced(e):
                continue
            self.adj[e.source].add(e.target)
            parallel[(e.source, e.target)].append(e)
            if direction == 'undirected':
                self.adj[e.target].add(e.source)
                parallel[(e.target, e.source)].append(e)
        # Parallel edges are different observations of the *same* graph link;
        # the best permitted record represents that link in each path.
        self.best = {key: max(edges, key=_edge_rank) for key, edges in parallel.items()}
        self.expansions = 0

    def _cost(self, ids):
        records = [self.best[(a, b)] for a, b in zip(ids, ids[1:])]
        return (len(records), sum(not _documented(e) for e in records),
                sum(not _sourced(e) for e in records), tuple(ids))

    def _shortest(self, start, end, max_hops, blocked_nodes=frozenset(), blocked_edges=frozenset()):
        first = (0, 0, 0, (start,))
        pending = [(first, start)]
        best = {start: first}
        while pending:
            cost, cur = heappop(pending)
            if cost != best[cur]:
                continue
            self.expansions += 1
            if self.expansions > MAX_EXPANSIONS:
                raise SearchBudgetExceeded()
            if cur == end:
                return cost[3]
            hops, undocumented, unsourced, path = cost
            if hops >= max_hops:
                continue
            for nxt in sorted(self.adj[cur]):
                pair = (cur, nxt) if self.direction == 'forward' else frozenset((cur, nxt))
                if nxt in blocked_nodes or pair in blocked_edges:
                    continue
                e = self.best[(cur, nxt)]
                candidate = (hops + 1, undocumented + int(not _documented(e)),
                             unsourced + int(not _sourced(e)), path + (nxt,))
                if nxt not in best or candidate < best[nxt]:
                    best[nxt] = candidate
                    heappush(pending, (candidate, nxt))
        return None

    def explore(self, source, target, *, max_hops=MAX_HOPS, max_paths=3,
                evidence='all', excluded=()):
        if source not in self.nodes or target not in self.nodes:
            raise HTTPException(404, 'Entity not found in this investigation')
        excluded = frozenset(excluded)
        if source in excluded or target in excluded:
            raise HTTPException(422, 'Source and target entities cannot be excluded')
        if excluded - self.nodes.keys():
            raise HTTPException(422, 'Excluded entity not found in this investigation')

        accepted = []
        candidates = []
        candidate_ids = set()
        budget_exhausted = False
        try:
            first = self._shortest(source, target, max_hops, blocked_nodes=excluded)
            if first is not None:
                accepted.append(first)
            # Yen's spur candidates retain previous candidates between rounds.
            while accepted and len(accepted) < max_paths:
                previous = accepted[-1]
                for i in range(len(previous) - 1):
                    root = previous[:i+1]
                    blocked = set()
                    for path in accepted:
                        if len(path) > i+1 and path[:i+1] == root:
                            pair = (path[i], path[i+1]) if self.direction == 'forward' else frozenset(path[i:i+2])
                            blocked.add(pair)
                    spur = self._shortest(root[-1], target, max_hops-i,
                                          blocked_nodes=excluded | set(root[:-1]),
                                          blocked_edges=blocked)
                    if spur is None:
                        continue
                    full = root[:-1] + spur
                    if len(full) != len(set(full)) or full in candidate_ids or full in accepted:
                        continue
                    heappush(candidates, (self._cost(full), full))
                    candidate_ids.add(full)
                if not candidates:
                    break
                _, next_path = heappop(candidates)
                candidate_ids.remove(next_path)
                accepted.append(next_path)
        except SearchBudgetExceeded:
            budget_exhausted = True

        paths = []
        for rank, ids in enumerate(accepted, 1):
            records = [self.best[(a, b)] for a, b in zip(ids, ids[1:])]
            paths.append({'rank': rank, 'hops': len(records),
                          'nodes': [_node(self.nodes[nid]) for nid in ids],
                          'steps': [_edge(e) for e in records],
                          'documentedSteps': sum(_documented(e) for e in records),
                          'sourcedSteps': sum(_sourced(e) for e in records)})
        if budget_exhausted:
            notice = 'Search budget reached. Returned paths are verified, but additional or better-ranked alternatives may exist.'
        elif not paths:
            notice = 'No path found within the selected direction, evidence filter, exclusions and hop limit.'
        else:
            notice = ('Paths are read-only investigative leads, not attribution. Undirected searches may traverse '
                      'edges backward; each supporting record retains its stored direction. Confidence labels '
                      'are categorical and are never treated as numerical probabilities.')
        return {'projectId': self.project.id, 'projectVersion': self.project.version,
                'source': _node(self.nodes[source]), 'target': _node(self.nodes[target]),
                'paths': paths, 'found': bool(paths), 'truncated': budget_exhausted,
                'maxPathsReached': len(paths) == max_paths,
                'expandedStates': self.expansions,
                'filters': {'direction': self.direction, 'evidence': evidence, 'maxHops': max_hops,
                            'maxPaths': max_paths, 'excludeNodeIds': sorted(excluded)},
                'notice': notice}


def explore_paths(project, source, target, *, max_hops=MAX_HOPS, max_paths=3,
                  evidence='all', direction='undirected', excluded=()):
    return PathExplorer(project, evidence=evidence, direction=direction).explore(
        source, target, max_hops=max_hops, max_paths=max_paths,
        evidence=evidence, excluded=excluded)
