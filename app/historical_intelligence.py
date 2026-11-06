"""Read-only, source-grounded historical review for Atlas v0.29.4.

A snapshot records the graph *as saved in Atlas*, not the state of the external
world at that time. Event time and record-creation time are never conflated.
"""
from __future__ import annotations

from datetime import datetime, timezone
from .temporal_intel import parse_date

MAX_EVENTS = 400
MAX_SNAPSHOTS = 40
MAX_CHANGES_PER_INTERVAL = 60

NODE_FIELDS = ('type', 'label', 'description', 'citation', 'url', 'externalId')
EDGE_FIELDS = ('source', 'target', 'label', 'confidence', 'citation', 'url', 'notes', 'provider', 'observedAt')
INFRA_TYPES = frozenset(('domain', 'ip', 'ip address', 'ipaddress', 'ipv4', 'ipv6', 'asn', 'autonomous system'))


def _utc(value):
    """Canonical UTC ISO string; absent/invalid clock metadata stays unknown."""
    if not value:
        return None
    if isinstance(value, datetime):
        # SQLite strips timezone information from server-generated UTC values.
        # Atlas writes these columns with utcnow(), so interpret stored naive
        # datetimes as UTC instead of silently dropping recorded timestamps.
        dt = (value.replace(tzinfo=timezone.utc) if value.tzinfo is None
              else value.astimezone(timezone.utc))
        return dt.isoformat(timespec='seconds').replace('+00:00', 'Z')
    try:
        dt = parse_date(str(value))
    except ValueError:
        return None
    return dt.isoformat(timespec='seconds').replace('+00:00', 'Z')


def _readable_time(value):
    if isinstance(value, str) and len(value) == 10:
        return value  # preserve the source's day-only precision
    return _utc(value)


def _graph_from_snapshot(snapshot):
    graph = snapshot.graph if isinstance(snapshot.graph, dict) else {}
    nodes = {}
    edges = {}
    for record in graph.get('nodes', []):
        if isinstance(record, dict) and isinstance(record.get('id'), str):
            nodes[record['id']] = {key: record.get(key, '') for key in NODE_FIELDS}
    for record in graph.get('edges', []):
        if isinstance(record, dict) and isinstance(record.get('id'), str):
            edges[record['id']] = {key: record.get(key, '') for key in EDGE_FIELDS}
    return nodes, edges


def _graph_current(project):
    nodes = {n.id: {'type': n.type, 'label': n.label, 'description': n.description,
                    'citation': n.citation, 'url': n.url, 'externalId': n.external_id}
             for n in project.nodes}
    edges = {e.id: {'source': e.source, 'target': e.target, 'label': e.label,
                    'confidence': e.confidence, 'citation': e.citation, 'url': e.url,
                    'notes': e.notes, 'provider': e.provider, 'observedAt': e.observed_at}
             for e in project.edges}
    return nodes, edges


def _classify(entity, before_nodes, after_nodes, before_edge=None, after_edge=None):
    if entity == 'entity':
        return 'infrastructure' if any(
            (value or {}).get('type', '').strip().lower() in INFRA_TYPES
            for value in (before_edge, after_edge)
        ) else 'other'
    for edge, nodes in ((before_edge, before_nodes), (after_edge, after_nodes)):
        if edge and any((nodes.get(edge.get(key), {}).get('type') or '').strip().lower() in INFRA_TYPES
                        for key in ('source', 'target')):
            return 'infrastructure'
    return 'other'


def _diff(before, after):
    old_nodes, old_edges = before
    new_nodes, new_edges = after
    results = []
    counts = {'entities': {'added': 0, 'removed': 0, 'modified': 0},
              'relationships': {'added': 0, 'removed': 0, 'modified': 0},
              'infrastructureRelationships': 0}
    for kind, old, new in (('entity', old_nodes, new_nodes), ('relationship', old_edges, new_edges)):
        for key in sorted(set(old) | set(new)):
            before_value = old.get(key)
            after_value = new.get(key)
            if before_value == after_value:
                continue
            action = 'added' if before_value is None else ('removed' if after_value is None else 'modified')
            counts['entities' if kind == 'entity' else 'relationships'][action] += 1
            category = _classify(kind, old_nodes, new_nodes, before_value, after_value)
            if kind == 'relationship' and category == 'infrastructure':
                counts['infrastructureRelationships'] += 1
            if len(results) < MAX_CHANGES_PER_INTERVAL:
                ref = after_value or before_value
                title = (ref.get('label', '') or ref.get('type', '') or key)
                if kind == 'relationship':
                    src = new_nodes.get(ref.get('source')) or old_nodes.get(ref.get('source')) or {}
                    dst = new_nodes.get(ref.get('target')) or old_nodes.get(ref.get('target')) or {}
                    title = f"{src.get('label') or ref.get('source')} → {dst.get('label') or ref.get('target')}: {title}"
                results.append({'recordId': key, 'recordType': kind, 'change': action,
                                'category': category, 'title': title,
                                'before': before_value, 'after': after_value})
    total = sum(sum(k.values()) for k in (counts['entities'], counts['relationships']))
    return {'counts': counts, 'totalChanges': total, 'changes': results,
            'truncatedChanges': total > len(results)}


def build_history(project, snapshots, observations, sources, *, total_snapshots=None):
    """Return bounded, project-scoped chronology and graph-state change history."""
    events = []

    def event(ident, origin, title, observed, recorded, ids=(), citation='', source_url='', confidence='Unverified'):
        observed_time = _readable_time(observed)
        recorded_time = _utc(recorded)
        if not observed_time and not recorded_time:
            return
        events.append({'id': ident, 'origin': origin, 'title': title,
                       'eventAt': observed_time, 'recordedAt': recorded_time,
                       'entityIds': [ident for ident in ids if isinstance(ident, str)][:100],
                       'citation': citation or '', 'sourceUrl': source_url or '',
                       'confidence': confidence or 'Unverified',
                       '_sort': _utc(observed) or recorded_time})

    for row in observations:
        event('observation:' + row.id, 'Analyst observation', row.title, row.start_at,
              row.recorded_at, row.entity_ids or [], row.citation, row.source_url, row.confidence)
    for row in sources:
        event('source:' + row.id, 'Case source', row.title, row.observed_at,
              row.created_at, row.entity_ids or [], row.citation, row.url)
    for row in project.edges:
        if row.observed_at:
            event('relationship:' + row.id, 'Graph relationship', row.label, row.observed_at,
                  None, (row.source, row.target), row.citation, row.url, row.confidence)
    for row in project.runs:
        event('run:' + str(row.id), 'Transform execution', row.subject, None, row.at,
              (), 'Provider: ' + row.provider)
    events.sort(key=lambda row: (row['_sort'], row['id']))
    n_events = len(events)
    visible = events[-MAX_EVENTS:]
    for row in visible:
        row.pop('_sort', None)

    ordered = sorted(snapshots, key=lambda x: (x.created_at, x.id))
    if total_snapshots is None:
        total_snapshots = len(ordered)
    intervals = []
    for before, after in zip(ordered, ordered[1:]):
        diff = _diff(_graph_from_snapshot(before), _graph_from_snapshot(after))
        intervals.append({'from': {'id': before.id, 'name': before.name, 'savedAt': _utc(before.created_at),
                                   'revision': before.graph_version},
                          'to': {'id': after.id, 'name': after.name, 'savedAt': _utc(after.created_at),
                                 'revision': after.graph_version}, **diff})
    if ordered:
        last = ordered[-1]
        current = _diff(_graph_from_snapshot(last), _graph_current(project))
        intervals.append({'from': {'id': last.id, 'name': last.name, 'savedAt': _utc(last.created_at),
                                   'revision': last.graph_version},
                          'to': {'id': None, 'name': 'Current saved graph', 'savedAt': None,
                                 'revision': project.version}, **current})
    return {'projectVersion': project.version,
            'summary': {'datedRecords': n_events, 'returnedRecords': len(visible),
                        'truncatedRecords': n_events > len(visible),
                        'recordedTimeKnown': sum(bool(e['recordedAt']) for e in events),
                        'eventTimeKnown': sum(bool(e['eventAt']) for e in events),
                        'snapshots': total_snapshots, 'returnedSnapshots': len(ordered),
                        'snapshotsTruncated': total_snapshots > len(ordered),
                        'intervals': len(intervals),
                        'changedIntervals': sum(1 for i in intervals if i['totalChanges'])},
            'events': visible, 'intervals': intervals,
            'notes': [
                'Event time comes from a source or analyst assertion; it is not independently verified.',
                'Recorded time is present only where Atlas saved an explicit timestamp. Older graph relationships may have no collection timestamp.',
                'Snapshot differences show changes in saved graph states, not necessarily historical changes in DNS, hosting, ownership, or the outside world.',
                'Only manually saved snapshots are compared; intermediate edits may be absent.',
                'Graph layout coordinates are excluded from historical comparison.',
            ]}
