"""v0.29.1: read-only, deterministic, source-linked investigation analysis.

All observations describe saved records rather than establish external facts.
The model hand-off contract is separate from execution: this module performs no
network calls, AI inference, persistence, or graph modifications.
"""
from __future__ import annotations

from .assistant import ai_status
from .investigation_briefing import build_briefing

MAX_FINDINGS = 14
MAX_QUESTIONS = 12
MAX_REFERENCES = 40
MAX_MODEL_CHARS = 18000


def _clip(value, limit=300):
    return str(value or '')[:limit]


def build_analysis(project):
    """Summarize a project from the current v0.29 briefing, with exact edge refs.

    Reference identifiers refer only to original saved edge IDs. No external
    source, ownership, identity or allegation is inferred from a relationship.
    """
    brief = build_briefing(project)
    edge_by_id = {edge.id: edge for edge in project.edges}
    node_by_id = {node.id: node for node in project.nodes}
    references = []
    ref_by_id = {}
    references_truncated = False

    def referenced(edge_ids):
        nonlocal references_truncated
        tags = []
        for edge_id in edge_ids:
            edge = edge_by_id.get(edge_id)
            if not edge or not ((edge.citation or '').strip() or (edge.url or '').strip()):
                continue
            if edge_id not in ref_by_id:
                if len(references) >= MAX_REFERENCES:
                    references_truncated = True
                    continue
                ref = 'R' + str(len(references) + 1)
                ref_by_id[edge_id] = ref
                source = node_by_id.get(edge.source)
                target = node_by_id.get(edge.target)
                references.append({
                    'ref': ref, 'edgeId': edge.id,
                    'sourceId': edge.source, 'targetId': edge.target,
                    'from': _clip(source.label if source else edge.source, 130),
                    'to': _clip(target.label if target else edge.target, 130),
                    'relationship': _clip(edge.label, 130),
                    'citation': _clip(edge.citation, 600),
                    'url': _clip(edge.url, 1000),
                    'provider': _clip(edge.provider, 80),
                    'confidence': _clip(edge.confidence, 50),
                    'observedAt': _clip(edge.observed_at, 80),
                })
            if edge_id in ref_by_id and ref_by_id[edge_id] not in tags:
                tags.append(ref_by_id[edge_id])
        return tags

    summary = brief['summary']
    findings = []

    def finding(kind, title, statement, ids=(), entity_id='', level='review'):
        if len(findings) < MAX_FINDINGS:
            findings.append({
                'id': 'F' + str(len(findings) + 1), 'kind': kind,
                'title': _clip(title, 180), 'statement': _clip(statement, 500),
                'evidenceRefs': referenced(ids),
                'edgeIds': list(dict.fromkeys(id_ for id_ in ids if id_ in edge_by_id))[:10],
                'entityId': entity_id, 'reviewStatus': level,
            })

    for group in brief['evidenceReviews']:
        flags = set(group['signals'])
        signals = []
        if 'explicit_claim_tension' in flags:
            signals.append('opposing directional assertions')
        if 'reused_reference' in flags:
            signals.append('reused source references')
        if 'multiple_publisher_domains' in flags:
            signals.append('references from multiple publisher domains')
        if not signals:
            continue
        finding(
            'saved_claim_review',
            f"{group['source']['label']} → {group['predicate']} → {group['target']['label']}",
            f"{group['assertionCount']} saved relationship assertions show " + ', '.join(signals) +
            '. These signals do not independently establish the underlying claim.',
            [edge['id'] for edge in group['evidence']], group['source']['id'],
            'priority' if 'explicit_claim_tension' in flags else 'review',
        )
    for connector in brief['connectors']:
        finding(
            'network_connector', connector['entity']['label'],
            f"Saved graph structure identifies this entity as a connector across {connector['distinctNeighbors']} "
            'distinct neighbors. Its network position is not evidence of identity, ownership or intent.',
            [edge['id'] for edge in connector['evidence']], connector['entity']['id'],
        )
    for hub in brief['hubs']:
        finding(
            'network_anchor', hub['entity']['label'],
            f"This entity has {hub['distinctNeighbors']} distinct graph neighbors and "
            f"{hub['sourceReferencedRelationships']} of {hub['savedRelationships']} saved relationship "
            'records with a citation or URL. Source presence is not verification.',
            [edge['id'] for edge in hub['evidence']], hub['entity']['id'],
        )

    prompts = {
        'review_conflicting_claims': 'Do the opposing saved statements refer to the same time, scope, and definition, and what original sources support each?',
        'missing_relationship_sources': 'Which original documents support the saved relationships that currently lack citations or source URLs?',
        'connector_evidence': 'What primary records support the links around this structural connector?',
        'disconnected_components': 'Is there documented evidence connecting any of the currently separate network components?',
        'hub_evidence': 'What original sources can establish or rule out the unsourced links around this network anchor?',
        'no_relationship_evidence': 'Which documented relationships should be added before drawing any network conclusions?',
    }
    questions = []
    for gap in brief['researchGaps'][:MAX_QUESTIONS]:
        questions.append({
            'id': 'Q' + str(len(questions) + 1), 'code': gap['code'],
            'question': prompts.get(gap['code'], 'What primary evidence could resolve this research gap?'),
            'explanation': _clip(gap['explanation'], 350),
            'entityId': gap['entityId'],
            'edgeIds': [e for e in gap['edgeIds'] if e in edge_by_id][:10],
            'evidenceRefs': referenced(gap['edgeIds']),
        })

    coverage = (
        f"The saved investigation contains {summary['entities']} entities and "
        f"{summary['relationships']} relationships. "
        f"{summary['sourceReferencedRelationships']} relationships include a saved citation or URL. "
        f"The graph has {summary['components']} connected component(s) and "
        f"{summary['structuralConnectors']} structural connector(s)."
    )
    status = ai_status()
    return {
        'projectId': project.id, 'version': project.version,
        'mode': 'deterministic', 'modelUsed': False, 'externalRequests': False,
        'overview': coverage,
        'coverage': summary,
        'findings': findings, 'researchQuestions': questions,
        'references': references,
        'limits': {'findings': MAX_FINDINGS, 'questions': MAX_QUESTIONS,
                   'references': MAX_REFERENCES, 'modelContextCharacters': MAX_MODEL_CHARS},
        'truncated': {
            'findings': len(brief['evidenceReviews']) + len(brief['connectors']) + len(brief['hubs']) > len(findings),
            'questions': len(brief['researchGaps']) > len(questions) or brief['truncated']['researchGaps'],
            'references': references_truncated,
            'upstreamBriefing': any(brief['truncated'].values()),
        },
        'provider': {'analysisMode': 'deterministic',
                     'configuredAssistant': status['provider'],
                     'assistantConfigured': status['configured'],
                     'modelInvocationAvailableHere': False},
        'methodology': (
            'Template-based summary of saved Atlas graph and evidence-correlation records. '
            'Relationship citation tags refer to saved edge records, not verified external facts. '
            'Missing references are never invented. Structural position, contradictory claims and '
            'multiple publisher domains require independent analyst review. No language model '
            'is invoked, no project data is sent externally, and no saved records are changed.'
        ),
    }
