"""Atlas v0.19: evidence-aware timelines, explicit geographic points and graph snapshot diffs.

Dates are source observations, not verified ground truth. Graph x/y are NEVER geographic.
No outbound geocoding or tile calls.
"""
from collections import Counter
from datetime import date, datetime, time, timezone
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, model_validator
from .schemas import CONFIDENCE


KINDS = ('Event', 'Observation', 'Publication', 'Infrastructure change', 'Hypothesis')


def parse_date(value: str) -> datetime:
    """Treat a date as a whole UTC calendar day; require offset for clock time."""
    try:
        if len(value) == 10:
            d = date.fromisoformat(value)
            return datetime.combine(d, time.min, timezone.utc)
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError('Timestamp needs a timezone offset')
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError) as err:
        raise ValueError('Expected YYYY-MM-DD or ISO-8601 timestamp with timezone') from err


def canonical_date(value: str) -> str:
    dt = parse_date(value)
    return dt.date().isoformat() if len(value) == 10 else dt.isoformat(timespec='seconds').replace('+00:00', 'Z')


class ObservationInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(default='Observation', max_length=35)
    startAt: str = Field(min_length=10, max_length=40)
    endAt: str = Field(default='', max_length=40)
    locationLabel: str = Field(default='', max_length=160)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    entityIds: list[str] = Field(default_factory=list, max_length=100)
    confidence: CONFIDENCE = 'Unverified'
    citation: str = Field(default='', max_length=600)
    sourceUrl: str = Field(default='', max_length=1000)
    notes: str = Field(default='', max_length=2000)
    projectVersion: int = Field(ge=1)

    @model_validator(mode='after')
    def validate_observation(self):
        if self.kind not in KINDS:
            raise ValueError('Unsupported observation kind')
        parse_date(self.startAt)
        if self.endAt and parse_date(self.endAt) < parse_date(self.startAt):
            raise ValueError('End date precedes start date')
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('Provide both latitude and longitude, or neither')
        if len(self.entityIds) != len(set(self.entityIds)):
            raise ValueError('Duplicate linked entities')
        if self.confidence == 'Documented' and not (self.citation.strip() or self.sourceUrl.strip()):
            raise ValueError('Documented observations require a citation or source URL')
        if self.sourceUrl:
            p = urlsplit(self.sourceUrl)
            if p.scheme not in ('http', 'https') or not p.netloc or p.username or p.password:
                raise ValueError('Source URL must be HTTP(S) and contain no credentials')
        return self


class ObservationDelete(BaseModel):
    projectVersion: int = Field(ge=1)


def serialize_observation(o):
    return {'id': o.id, 'title': o.title, 'kind': o.kind, 'startAt': o.start_at,
            'endAt': o.end_at, 'locationLabel': o.location_label, 'latitude': o.latitude,
            'longitude': o.longitude, 'entityIds': o.entity_ids, 'confidence': o.confidence,
            'citation': o.citation, 'sourceUrl': o.source_url, 'notes': o.notes,
            'recordedAt': o.recorded_at.isoformat() if o.recorded_at else ''}


def timeline(project, observations, sources, max_items=500):
    """Structured event stream, with original evidence labels and provenance."""
    valid_ids = {n.id for n in project.nodes}
    items = []
    def append(ident, when, title, kind, origin, entities, citation='', url='', confidence='Unverified', lat=None, lon=None, place='', end=''):
        try:
            dt = parse_date(when)
        except ValueError:
            return
        items.append({'id': ident, 'startAt': when, 'endAt': end, 'title': title,
                      'kind': kind, 'origin': origin, 'entityIds': [i for i in entities if i in valid_ids],
                      'citation': citation, 'sourceUrl': url, 'confidence': confidence,
                      'latitude': lat, 'longitude': lon, 'locationLabel': place,
                      '_sort': dt})
    for o in observations:
        append(o.id, o.start_at, o.title, o.kind, 'Analyst observation', o.entity_ids,
               o.citation, o.source_url, o.confidence, o.latitude, o.longitude, o.location_label, o.end_at)
    for e in project.edges:
        if e.observed_at:
            append('edge:' + e.id, e.observed_at, e.label, 'Relationship observed', 'Graph relationship',
                   [e.source, e.target], e.citation, e.url, e.confidence)
    for r in project.runs:
        if r.at:
            append('run:' + str(r.id), r.at, r.subject, 'Transform executed', 'Transform history', [],
                   'Provider: ' + r.provider)
    for s in sources:
        if s.observed_at:
            append('source:' + s.id, s.observed_at, s.title, 'Source recorded', 'Case source', s.entity_ids,
                   s.citation, s.url, 'Unverified')
    items.sort(key=lambda e: (e['_sort'], e['id']))
    total = len(items)
    counts = dict(sorted(Counter(e['origin'] for e in items).items()))
    coords = sum(e['latitude'] is not None and e['longitude'] is not None for e in items)
    documented = sum(bool(e['citation'] or e['sourceUrl']) for e in items)
    visible = items[-max_items:]
    for e in visible:
        del e['_sort']
    return {'items': visible, 'summary': {'total': total, 'returned': len(visible),
           'truncated': total > len(visible), 'geolocated': coords, 'sourceLinked': documented,
           'byOrigin': counts}, 'notes': ['Graph coordinates are not geographic coordinates.',
           'Events and locations are observations, not independently verified facts.',
           'No external geocoding or map tile providers are contacted.']}


def snapshot_difference(project, snapshot):
    """Compare stored graph states, not historical real-world truth or observation records."""
    older = snapshot.graph
    now_nodes = {n.id: {'id': n.id, 'label': n.label, 'type': n.type, 'description': n.description,
                         'citation': n.citation, 'url': n.url, 'externalId': n.external_id} for n in project.nodes}
    now_edges = {e.id: {'id': e.id, 'source': e.source, 'target': e.target, 'label': e.label,
                         'confidence': e.confidence, 'citation': e.citation, 'url': e.url,
                         'notes': e.notes, 'provider': e.provider, 'observedAt': e.observed_at} for e in project.edges}
    # Ignore graph layout-only coordinate changes in semantic comparisons.
    old_nodes = {n['id']: {k:v for k,v in n.items() if k not in ('x', 'y')} for n in older.get('nodes', [])}
    old_edges = {e['id']: e for e in older.get('edges', [])}
    def delta(left, right):
        a=set(left);b=set(right)
        return {'added': sorted(b-a), 'removed': sorted(a-b),
                'modified': sorted(k for k in a&b if left[k] != right[k])}
    return {'snapshotId': snapshot.id, 'snapshotName': snapshot.name,
            'snapshotVersion': snapshot.graph_version, 'currentVersion': project.version,
            'entities': delta(old_nodes, now_nodes), 'relationships': delta(old_edges, now_edges),
            'note': 'Comparison covers saved graph records only; moving a node does not count as a semantic change.'}
