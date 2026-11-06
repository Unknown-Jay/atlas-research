"""Disposable SQLite read benchmark; never accesses live Atlas databases.

Compares legacy full-graph hydration to metadata-only summary and bounded
record pages. Timings are environment-specific observations, not CI thresholds.
Usage: python -m scripts.benchmark_project_reads --nodes 2000 --edges 5000
"""
import argparse
import json
import time
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Project, Node, Edge
from app.main import get_project, graph_summary, graph_records, list_case_sources


def run(nodes=500, edges=1200):
    if not 2 <= nodes <= 2000 or not 0 <= edges <= 8000:
        raise ValueError('Require 2–2000 nodes and 0–8000 edges')
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False},
                           poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(insert(Project), {'id': 'synthetic', 'title': 'Synthetic benchmark', 'version': 1})
            connection.execute(insert(Node), [
                {'project_id': 'synthetic', 'id': f'n{i:05d}', 'ordinal': i,
                 'type': 'Domain', 'label': f'Synthetic {i}'} for i in range(nodes)])
            if edges:
                connection.execute(insert(Edge), [
                    {'project_id': 'synthetic', 'id': f'e{i:05d}', 'ordinal': i,
                     'source': f'n{i % nodes:05d}',
                     'target': f'n{(i + 1 + i // nodes) % nodes:05d}', 'label': 'linked'}
                    for i in range(edges)])
        timings = {}
        def measure(name, operation):
            with Session(engine) as db:
                start = time.perf_counter()
                value = operation(db)
                timings[name] = round((time.perf_counter() - start) * 1000, 2)
                return value
        full = measure('legacy_full_graph_load_ms', lambda db: get_project(db, 'synthetic'))
        summary = measure('graph_summary_ms', lambda db: graph_summary('synthetic', db))
        first_nodes = measure('first_200_nodes_ms', lambda db: graph_records('synthetic', 'nodes', 1, 200, None, db))
        first_edges = measure('first_200_edges_ms', lambda db: graph_records('synthetic', 'edges', 1, 200, None, db))
        measure('empty_sources_list_ms', lambda db: list_case_sources('synthetic', db))
        assert len(full.nodes) == nodes and len(full.edges) == edges
        assert summary['nodes'] == nodes and summary['edges'] == edges
        assert len(first_nodes['records']) == min(200, nodes)
        assert len(first_edges['records']) == min(200, edges)
        return {'dataset': 'synthetic disposable SQLite; no network', 'nodes': nodes, 'edges': edges,
                'pageLimit': 200, 'timingsMs': timings}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes', type=int, default=500)
    parser.add_argument('--edges', type=int, default=1200)
    args = parser.parse_args()
    print(json.dumps(run(args.nodes, args.edges), indent=2))


if __name__ == '__main__':
    main()
