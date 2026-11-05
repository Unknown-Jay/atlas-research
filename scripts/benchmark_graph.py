"""Repeatable, fictional-data performance benchmark (no external OSINT requests).

Usage: python -m scripts.benchmark_graph --nodes 500 --edges 1200
Prints JSON timings. Values are observations, NOT fixed CI pass thresholds.
"""
import argparse
import json
import random
import time
from types import SimpleNamespace

from app.graph_intelligence import GraphIndex
from app import data_integration
from app.schemas import DataImportRequest


def generated_graph(node_count=500, edge_count=1200, seed=21):
    if node_count < 2 or node_count > 1500 or edge_count < node_count - 1 or edge_count > 4000:
        raise ValueError('Require 2–1500 nodes and nodes-1 ≤ edges ≤ 4000')
    rng = random.Random(seed)
    nodes = [SimpleNamespace(id=f'n{i:04d}', label=f'Fictional entity {i}',
                             type=('Organization' if i % 3 == 0 else 'Domain'))
             for i in range(node_count)]
    pairs = {(i, i + 1) for i in range(node_count - 1)}
    while len(pairs) < edge_count:
        a, b = sorted(rng.sample(range(node_count), 2))
        pairs.add((a, b))
    edges = [SimpleNamespace(id=f'e{i:05d}', source=f'n{a:04d}', target=f'n{b:04d}',
                            label='linked', confidence='Documented',
                            citation='Synthetic benchmark reference', url='',
                            provider='', observed_at='')
             for i, (a, b) in enumerate(sorted(pairs))]
    return SimpleNamespace(id='synthetic', version=1, nodes=nodes, edges=edges)


def run(node_count=500, edge_count=1200, seed=21):
    project = generated_graph(node_count, edge_count, seed)
    timings = {}
    def measure(name, operation):
        started = time.perf_counter()
        result = operation()
        timings[name] = round((time.perf_counter() - started) * 1000, 2)
        return result
    index = measure('index_ms', lambda: GraphIndex(project))
    components = measure('components_ms', index.components)
    measure('clusters_ms', index.clusters)
    measure('shortest_path_ms', lambda: index.shortest_path(project.nodes[0].id, project.nodes[-1].id))
    candidates, capped = measure('correlation_ms', index.correlations)
    node_csv = 'id,type,label\n' + ''.join(f'{n.id},{n.type},{n.label}\n' for n in project.nodes)
    edge_csv = 'id,source,target,label,confidence,citation\n' + ''.join(
        f'{e.id},{e.source},{e.target},linked,Documented,Synthetic benchmark reference\n' for e in project.edges)
    payload = DataImportRequest(format='csv', nodesCsv=node_csv, edgesCsv=edge_csv)
    empty = SimpleNamespace(nodes=[], edges=[])
    imported = measure('import_preview_ms', lambda: data_integration.prepare(payload, empty))
    assert imported['summary']['newNodes'] == node_count, imported['summary']
    assert imported['summary']['newEdges'] == edge_count, imported['summary']
    return {'dataset': 'synthetic, non-identifying', 'nodes': node_count, 'edges': edge_count,
            'componentCount': len(components), 'candidateCount': len(candidates),
            'correlationsTruncated': capped, 'timingsMs': timings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes', type=int, default=500)
    parser.add_argument('--edges', type=int, default=1200)
    parser.add_argument('--seed', type=int, default=21)
    args = parser.parse_args()
    print(json.dumps(run(args.nodes, args.edges, args.seed), indent=2))


if __name__ == '__main__':
    main()
