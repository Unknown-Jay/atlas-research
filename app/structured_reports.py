"""Atlas v0.29.2: read-only, deterministic investigation report exports.

The exports are drafts of SAVED records, not validated factual conclusions.
They never perform third-party requests, graph writes or model inference.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from types import SimpleNamespace

from pydantic import BaseModel, Field, model_validator

from .analysis_workspace import build_analysis
from .evidence_provenance import record_digest

MAX_ENTITIES = 2000
MAX_RELATIONSHIPS = 5000
MAX_SOURCES = 2000


class StructuredReportRequest(BaseModel):
    format: str = Field(default='markdown', pattern=r'^(markdown|text|json)$')
    projectVersion: int = Field(ge=1)
    selectedEntityIds: list[str] = Field(default_factory=list, max_length=2000)
    includeEntities: bool = True
    includeRelationships: bool = True
    includeSources: bool = True
    includeTimeline: bool = True
    includeAnalysis: bool = True
    redactSourceUrls: bool = False
    analystNotes: str = Field(default='', max_length=3000)

    @model_validator(mode='after')
    def check_unique_selection(self):
        if len(self.selectedEntityIds) != len(set(self.selectedEntityIds)):
            raise ValueError('Selected entity IDs must be unique')
        return self


def _line(value):
    """Keep user-provided fields on one line in both text formats."""
    return ' '.join(str(value or '').split())


def _md(value):
    # Escape Markdown control characters, including possible HTML in saved data.
    return re.sub(r'([\\`*_{}\[\]#<>])', r'\\\1', _line(value))


def _safe_url(value, redact):
    return '' if redact else _line(value)


def _ordinal(items):
    return sorted(items, key=lambda item: (getattr(item, 'ordinal', 0), item.id))


def _ref(prefix, index):
    return f'{prefix}{index:04d}'


def _report_data(project, sources, options: StructuredReportRequest):
    all_nodes = _ordinal(project.nodes)
    selected = set(options.selectedEntityIds)
    all_ids = {node.id for node in all_nodes}
    if selected - all_ids:
        raise ValueError('Selected entities must belong to the current investigation')
    nodes = [node for node in all_nodes if not selected or node.id in selected]
    included = {node.id for node in nodes}
    edges = [edge for edge in _ordinal(project.edges)
             if edge.source in included and edge.target in included]
    ordered_sources = sorted(sources, key=lambda row: (row.title.casefold(), row.id))
    # Sources with no entity links describe the whole project; omit them from a
    # selected-entities export to avoid leaking unrelated case-wide material.
    if selected:
        ordered_sources = [row for row in ordered_sources
                           if set(row.entity_ids or []) & included]
    if len(nodes) > MAX_ENTITIES or len(edges) > MAX_RELATIONSHIPS or len(ordered_sources) > MAX_SOURCES:
        raise ValueError('Report exceeds safe export limits; select fewer entities to narrow the scope')

    node_refs = {node.id: _ref('N', i) for i, node in enumerate(nodes, 1)}
    edge_refs = {edge.id: _ref('E', i) for i, edge in enumerate(edges, 1)}
    node_labels = {node.id: _line(node.label) for node in nodes}
    entity_rows = [{
        'ref': node_refs[node.id], 'id': node.id, 'recordSha256': record_digest('node', node), 'label': _line(node.label),
        'type': _line(node.type), 'description': _line(node.description),
        'citation': _line(node.citation), 'url': _safe_url(node.url, options.redactSourceUrls),
        'externalId': _line(getattr(node, 'external_id', '')),
    } for node in nodes]
    edge_rows = [{
        'ref': edge_refs[edge.id], 'id': edge.id, 'recordSha256': record_digest('edge', edge), 'sourceId': edge.source,
        'targetId': edge.target, 'from': node_labels[edge.source],
        'to': node_labels[edge.target], 'relationship': _line(edge.label),
        'confidence': _line(edge.confidence), 'provider': _line(edge.provider),
        'citation': _line(edge.citation), 'url': _safe_url(edge.url, options.redactSourceUrls),
        'notes': _line(edge.notes), 'observedAt': _line(edge.observed_at),
    } for edge in edges]
    source_rows = [{
        'ref': _ref('S', i), 'id': row.id, 'recordSha256': record_digest('source', row), 'title': _line(row.title),
        'citation': _line(row.citation), 'url': _safe_url(row.url, options.redactSourceUrls),
        'notes': _line(row.notes), 'observedAt': _line(row.observed_at),
        'linkedEntityIds': [id_ for id_ in (row.entity_ids or []) if id_ in included],
        'registeredAt': row.created_at.isoformat() if getattr(row, 'created_at', None) else '',
    } for i, row in enumerate(ordered_sources, 1)]

    timeline = [
        {'date': edge['observedAt'], 'ref': edge['ref'], 'type': 'relationship',
         'description': f"{edge['from']} → {edge['relationship']} → {edge['to']}"}
        for edge in edge_rows if edge['observedAt'] and options.includeRelationships
    ] + [
        {'date': source['observedAt'], 'ref': source['ref'], 'type': 'case_source',
         'description': source['title']}
        for source in source_rows if source['observedAt'] and options.includeSources
    ]
    def date_key(row):
        try:
            date = datetime.fromisoformat(row['date'].replace('Z', '+00:00'))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return (0, date.astimezone(timezone.utc).isoformat(), row['ref'])
        except ValueError:
            # Keep nonstandard saved dates visible but don't intermix them
            # with ISO chronology as though they were verified timestamps.
            return (1, row['date'], row['ref'])
    timeline.sort(key=date_key)

    analysis = None
    if options.includeAnalysis:
        # Analyze ONLY scoped records, preventing omissions from being
        # reintroduced through full-project findings or research questions.
        subset = SimpleNamespace(id=project.id, version=project.version,
                                 nodes=nodes, edges=edges)
        raw = build_analysis(subset)
        analysis = {
            'overview': raw['overview'], 'methodology': raw['methodology'],
            'findings': [
                {'id': item['id'], 'kind': item['kind'], 'title': item['title'],
                 'statement': item['statement'], 'reviewStatus': item['reviewStatus'],
                 'evidenceRefs': [edge_refs[id_] for id_ in item['edgeIds'] if id_ in edge_refs],
                 'entityRef': node_refs.get(item['entityId'], '')}
                for item in raw['findings']
            ],
            'researchQuestions': [
                {'id': item['id'], 'question': item['question'],
                 'explanation': item['explanation'],
                 'evidenceRefs': [edge_refs[id_] for id_ in item['edgeIds'] if id_ in edge_refs],
                 'entityRef': node_refs.get(item['entityId'], '')}
                for item in raw['researchQuestions']
            ],
            'truncated': raw['truncated'],
        }
    referenced_count = sum(bool(edge['citation'] or edge['url']) for edge in edge_rows)
    return {
        'schemaVersion': 'atlas-report/1', 'generator': 'Atlas Research 0.29.3',
        'projectId': project.id, 'projectTitle': _line(project.title),
        'projectVersion': project.version,
        'generatedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'scope': 'selected_entities' if selected else 'full_investigation',
        'selectedEntityIds': [node.id for node in nodes] if selected else [],
        'summary': {
            'entities': len(nodes), 'relationships': len(edges),
            'documentedRelationships': referenced_count,
            'sourceCoveragePercent': round(100 * referenced_count / len(edges)) if edges else 0,
            'registeredSources': len(source_rows), 'datedObservations': len(timeline),
        },
        'sections': {
            'entities': options.includeEntities,
            'relationships': options.includeRelationships,
            'sources': options.includeSources,
            'timeline': options.includeTimeline,
            'analysis': options.includeAnalysis,
        },
        'urlFieldsRedacted': options.redactSourceUrls,
        'entities': entity_rows if options.includeEntities else [],
        'relationships': edge_rows if options.includeRelationships else [],
        'sources': source_rows if options.includeSources else [],
        'timeline': timeline if options.includeTimeline else [],
        'analysis': analysis,
        'integrity': {
            'algorithm': 'SHA-256', 'scope': 'included saved records only',
            'digestMeaning': (
                'recordSha256 hashes the complete original persisted Atlas record, '
                'including fields omitted or redacted from the report. It does not '
                'authenticate a cited external source or verify a factual assertion.'
            ),
        },
        'analystNotes': options.analystNotes.strip(),
        'methodology': (
            'This report describes saved investigation records and deterministic, '
            'rule-based review signals. Citations and source URLs indicate recorded '
            'references, not independent verification. Graph proximity, provider '
            'mentions, confidence labels and matching identifiers do not establish '
            'identity, ownership, intent or wrongdoing. Observation dates are saved '
            'record values, not independently checked timestamps. No model or external '
            'provider is called during export. Excluded sections and selected-entity '
            'scope limit this report; this is not a full forensic export.'
        ),
        'privacyNotice': (
            'URL redaction removes dedicated URL fields only; free-text '
            'descriptions, citations, notes and identifiers may still contain '
            'sensitive information. Review the file before sharing.'
        ),
    }


def _render_lines(report, markdown: bool):
    lines = []
    def add(text=''):
        lines.append(text)
    def heading(label, level=2):
        if lines and lines[-1] != '':
            add()
        if markdown:
            # Generated evidence tags are deliberately left as plain searchable
            # reference strings; the user-controlled heading suffix is escaped.
            generated_ref = re.match(r'^(\[[ENS]\d{4}\]) (.+)$', label)
            safe_label = (generated_ref.group(1) + ' ' + _md(generated_ref.group(2))
                          if generated_ref else _md(label))
            add('#' * level + ' ' + safe_label)
        else:
            add(label.upper()); add(('=' if level == 1 else '-') * len(label))
        add()
    def field(label, value):
        add(f"- **{label}:** {_md(value)}" if markdown else f"  {label}: {_line(value)}")
    def entry(text):
        add(f"- {_md(text)}" if markdown else f"  - {_line(text)}")
    def reference_line(refs):
        if refs:
            formatted = ', '.join('[' + ref + ']' for ref in refs)
            add('- **Saved relationship records:** ' + formatted if markdown
                else '  Saved relationship records: ' + formatted)
        else:
            field('Saved relationship records', 'None linked (review independently)')

    heading('Atlas Investigation Report', 1)
    field('Investigation', report['projectTitle'])
    field('Project ID', report['projectId'])
    field('Saved revision', report['projectVersion'])
    field('Generated (UTC)', report['generatedAt'])
    field('Scope', report['scope'].replace('_', ' '))
    field('Analysis mode', 'deterministic; no AI or external lookups')
    add()

    s = report['summary']
    heading('Executive overview')
    add(_md(f"This report covers {s['entities']} saved entities and {s['relationships']} saved "
            f"relationships. {s['documentedRelationships']} relationships have a recorded "
            f"citation or source URL ({s['sourceCoveragePercent']}% source-reference coverage). "
            f"It includes {s['registeredSources']} registered case sources and "
            f"{s['datedObservations']} dated entries in the selected scope.") if markdown else
        f"This report covers {s['entities']} saved entities and {s['relationships']} saved "
        f"relationships. {s['documentedRelationships']} relationships have a recorded "
        f"citation or source URL ({s['sourceCoveragePercent']}% source-reference coverage). "
        f"It includes {s['registeredSources']} registered case sources and "
        f"{s['datedObservations']} dated entries in the selected scope.")
    add()

    if report['analysis'] is not None:
        a = report['analysis']
        heading('Analytical observations (review required)')
        add(_md(a['overview']) if markdown else _line(a['overview'])); add()
        if not a['findings']:
            entry('No notable deterministic review observations in the selected scope.')
        for finding in a['findings']:
            heading(f"{finding['id']}: {finding['title']}", 3)
            field('Review status', finding['reviewStatus'])
            field('Observation', finding['statement'])
            reference_line(finding['evidenceRefs'])
            if finding['entityRef']:
                add('- **Entity record:** [' + finding['entityRef'] + ']' if markdown
                    else '  Entity record: [' + finding['entityRef'] + ']')
            add()
        heading('Research questions')
        if not a['researchQuestions']:
            entry('No specific research questions generated by deterministic rules.')
        for item in a['researchQuestions']:
            heading(f"{item['id']}: {item['question']}", 3)
            field('Reason', item['explanation'])
            reference_line(item['evidenceRefs'])
            add()
        if any(a['truncated'].values()):
            entry('Analysis is bounded; some findings or upstream references were omitted.')
            add()
    if report['sections']['timeline']:
        heading('Chronology of saved observations')
        if not report['timeline']:
            entry('No dated relationships or registered case sources in the selected scope.')
        for item in report['timeline']:
            if markdown:
                add(f"- {_md(item['date'])} | [{item['ref']}] | {_md(item['description'])}")
            else:
                entry(f"{item['date']} | [{item['ref']}] | {item['description']}")
        add()
    if report['sections']['entities']:
        heading('Entity register')
        if not report['entities']:
            entry('No saved entities in the selected scope.')
        for item in report['entities']:
            heading(f"[{item['ref']}] {item['label']} ({item['type']})", 3)
            field('Original entity ID', item['id'])
            field('Saved-record SHA-256', item['recordSha256'])
            if item['description']: field('Description', item['description'])
            if item['externalId']: field('External identifier', item['externalId'])
            if item['citation']: field('Citation', item['citation'])
            if item['url']: field('Source URL', item['url'])
            add()
    if report['sections']['relationships']:
        heading('Relationship evidence register')
        if not report['relationships']:
            entry('No saved relationships in the selected scope.')
        for item in report['relationships']:
            heading(f"[{item['ref']}] {item['from']} → {item['relationship']} → {item['to']}", 3)
            field('Original relationship ID', item['id'])
            field('Saved-record SHA-256', item['recordSha256'])
            field('Entity IDs', f"{item['sourceId']} → {item['targetId']}")
            field('Confidence label', item['confidence'] or 'Unverified')
            field('Provider', item['provider'] or 'Not recorded')
            field('Observation date', item['observedAt'] or 'Not recorded')
            field('Source citation', item['citation'] or 'Not recorded')
            if item['url']: field('Source URL', item['url'])
            if item['notes']: field('Saved notes', item['notes'])
            add()
    if report['sections']['sources']:
        heading('Registered case sources')
        if not report['sources']:
            entry('No registered case sources in the selected scope.')
        for item in report['sources']:
            heading(f"[{item['ref']}] {item['title']}", 3)
            field('Original source ID', item['id'])
            field('Saved-record SHA-256', item['recordSha256'])
            field('Citation', item['citation'] or 'Not recorded')
            field('Observation date', item['observedAt'] or 'Not recorded')
            if item['registeredAt']: field('Registered at', item['registeredAt'])
            if item['url']: field('Source URL', item['url'])
            if item['notes']: field('Saved notes', item['notes'])
            if item['linkedEntityIds']: field('Linked entity IDs', ', '.join(item['linkedEntityIds']))
            add()
    heading('Analyst commentary (not independently verified)')
    add(_md(report['analystNotes']) if markdown else _line(report['analystNotes'])
        if report['analystNotes'] else 'No analyst commentary provided.')
    add()
    heading('Evidence integrity (saved-record SHA-256)')
    add(_md(report['integrity']['digestMeaning']) if markdown
        else _line(report['integrity']['digestMeaning']))
    add()
    heading('Methodology and limitations')
    add(_md(report['methodology']) if markdown else _line(report['methodology'])); add()
    if report['urlFieldsRedacted']:
        entry('Dedicated source URL fields were intentionally omitted.')
    add(_md(report['privacyNotice']) if markdown else _line(report['privacyNotice']))
    add()
    return '\n'.join(lines).rstrip() + '\n'


def generate_structured_report(project, sources, options: StructuredReportRequest):
    """Build one downloadable report from a validated, current project revision."""
    report = _report_data(project, sources, options)
    fmt = options.format
    content = (json.dumps(report, ensure_ascii=False, indent=2) + '\n' if fmt == 'json'
               else _render_lines(report, markdown=(fmt == 'markdown')))
    ext = {'markdown': 'md', 'text': 'txt', 'json': 'json'}[fmt]
    safe_title = re.sub(r'[^a-zA-Z0-9_-]+', '-', report['projectTitle']).strip('-')[:45] or 'investigation'
    day = report['generatedAt'][:10]
    return {
        'projectId': project.id, 'projectVersion': project.version,
        'format': fmt, 'fileName': f'atlas-{safe_title}-v{project.version}-{day}.{ext}',
        'mediaType': {'markdown': 'text/markdown', 'text': 'text/plain', 'json': 'application/json'}[fmt],
        'content': content, 'summary': report['summary'],
        'redacted': options.redactSourceUrls,
    }
