"""Read-only, provenance-first heuristics over a saved investigation graph.

No external services or language models are called. The report summarizes
metadata completeness, not factual truth, entity identity, or source quality.
"""
from collections import Counter, defaultdict

MAX_ISSUES = 100


def analyze_project(project):
    nodes = list(project.nodes)
    edges = list(project.edges)
    by_id = {node.id: node for node in nodes}
    degree = Counter()
    relationship_keys = defaultdict(list)
    confidence = Counter()
    for edge in edges:
        confidence[edge.confidence] += 1
        degree[edge.source] += 1
        degree[edge.target] += 1
        # This detects repeated *directed* descriptions, not contradictory facts.
        relationship_keys[(edge.source, edge.target, edge.label.strip().casefold())].append(edge)

    unsourced_edges = [edge for edge in edges if not (edge.citation.strip() or edge.url.strip())]
    unsourced_nodes = [node for node in nodes if not (node.citation.strip() or node.url.strip())]
    isolated_nodes = [node for node in nodes if degree[node.id] == 0]
    timestamp_missing = [edge for edge in edges if edge.provider.strip() and not edge.observed_at.strip()]
    repeated_groups = [group for group in relationship_keys.values() if len(group) > 1]

    issues = []

    def record(code, severity, title, detail, action, *, edge=None, node=None):
        if len(issues) >= MAX_ISSUES:
            return
        issues.append({
            "code": code,
            "severity": severity,
            "title": title,
            "detail": detail,
            "action": action,
            "edgeId": edge.id if edge else None,
            "entityId": node.id if node else None,
            "entityLabel": node.label if node else None,
            "sourceLabel": by_id[edge.source].label if edge and edge.source in by_id else None,
            "targetLabel": by_id[edge.target].label if edge and edge.target in by_id else None,
        })

    # Prioritize asserted connections that lack any source reference.
    for edge in unsourced_edges:
        if edge.confidence in {"Documented", "Probable"}:
            record("unsupported_claim", "high", "Asserted relationship without a cited source",
                   f"'{edge.label}' is marked {edge.confidence} but has no citation or source URL.",
                   "Add a traceable source, or mark this relationship Unverified.", edge=edge)
    for edge in edges:
        if edge.confidence == "Unverified":
            record("unverified_link", "medium", "Unverified relationship",
                   f"'{edge.label}' is an unverified relationship, even if a reference is present.",
                   "Check an independent primary source before treating the link as established.", edge=edge)
    for edge in timestamp_missing:
        record("missing_observation_date", "medium", "Imported observation has no timestamp",
               f"'{edge.label}' names a provider but has no observation date.",
               "Record when the provider response was observed; historical records need not be current.", edge=edge)
    for group in repeated_groups:
        record("duplicate_link", "low", "Repeated relationship description",
               f"{len(group)} links share the same source, target and relationship label.",
               "Compare source records before consolidating; repeated evidence may be intentional.", edge=group[0])
    for node in isolated_nodes:
        record("isolated_entity", "low", "Entity has no relationships",
               "This entity is not connected to any other entity in the saved graph.",
               "Check whether it belongs in this investigation or needs a documented relationship.", node=node)

    # Recommendations are *research prompts*, not newly asserted facts.
    recommendations = []
    if unsourced_edges:
        recommendations.append({"title": "Improve relationship provenance",
                                "detail": f"{len(unsourced_edges)} relationship(s) lack a citation and source URL. Check supporting records before drawing conclusions."})
    if confidence["Unverified"]:
        recommendations.append({"title": "Revisit unverified links",
                                "detail": f"{confidence['Unverified']} relationship(s) remain unverified; prioritize independent primary sources."})
    if isolated_nodes:
        recommendations.append({"title": "Review disconnected entities",
                                "detail": f"{len(isolated_nodes)} entity/entities are isolated; avoid inventing connections just to complete the network."})
    if timestamp_missing:
        recommendations.append({"title": "Add observation dates",
                                "detail": f"{len(timestamp_missing)} provider-derived link(s) lack observation timestamps."})
    if not edges and nodes:
        recommendations.append({"title": "Build a documented relationship",
                                "detail": "Choose two entities and record evidence that supports a specific link before connecting them."})
    if not nodes:
        recommendations.append({"title": "Start with a research question",
                                "detail": "Add a clearly scoped entity, document its source, then expand through reviewed findings."})
    if not recommendations:
        recommendations.append({"title": "Review source quality",
                                "detail": "All checked metadata fields are populated. Manually verify source reliability, relevance and date; this tool cannot certify accuracy."})

    counts = {
        "entities": len(nodes),
        "relationships": len(edges),
        "documented": confidence["Documented"],
        "probable": confidence["Probable"],
        "unverified": confidence["Unverified"],
        "relationshipsMissingSources": len(unsourced_edges),
        "entitiesMissingSources": len(unsourced_nodes),
        "isolatedEntities": len(isolated_nodes),
        "providerLinksWithoutDate": len(timestamp_missing),
        "duplicateDescriptionGroups": len(repeated_groups),
    }
    # Counts reflect independent *checks*: a link can trigger multiple issues.
    total_issues = (sum(e.confidence in {"Documented", "Probable"} for e in unsourced_edges)
                    + confidence["Unverified"] + len(timestamp_missing)
                    + len(repeated_groups) + len(isolated_nodes))
    return {
        "projectId": project.id,
        "title": project.title,
        "version": project.version,
        "summary": counts,
        "issues": issues,
        "totalIssues": total_issues,
        "issuesTruncated": total_issues > len(issues),
        "recommendations": recommendations,
        "methodology": ("Deterministic, read-only checks of the saved graph's citation, confidence, "
                        "provider, timestamp, and connection metadata. A reference's presence is not "
                        "proof that its contents are correct. No new entities or conclusions are inferred, "
                        "no external requests are made, and no AI model is used."),
    }
