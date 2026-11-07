"""Deterministic, source-linked, printable HTML case report generation.

Never ask an LLM to fabricate evidence. All report claims come from saved graph
records and case source entries. Text and URLs are HTML-escaped.
"""
from collections import Counter
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit


def build_report(project, sources, captures=()):
    nodes = list(project.nodes)
    edges = list(project.edges)
    types = Counter(n.type for n in nodes)
    evidence_count = sum(bool(e.citation.strip() or e.url.strip()) for e in edges)
    generated = datetime.now(timezone.utc).isoformat()
    summary = {
        'entities': len(nodes), 'relationships': len(edges), 'documentedRelationships': evidence_count,
        'sourceCoveragePercent': round(100 * evidence_count / len(edges)) if edges else 0,
        'registeredSources': len(sources), 'preservedCaptures': len(captures), 'entityTypes': dict(sorted(types.items())),
    }
    def h(value):
        return escape(str(value or ''), quote=True)
    def urltext(value):
        value = str(value or '').strip()
        parsed = urlsplit(value)
        return f'<a href="{h(value)}" rel="noopener noreferrer">{h(value)}</a>' if parsed.scheme in ('https', 'http') and parsed.netloc else h(value)
    def row(parts):
        return '<tr>' + ''.join(f'<td>{part}</td>' for part in parts) + '</tr>'
    nmap = {n.id: n.label for n in nodes}
    node_rows = ''.join(row([h(n.label), h(n.type), h(n.description), h(n.citation), urltext(n.url)]) for n in nodes)
    edge_rows = ''.join(row([h(nmap.get(e.source, e.source)), h(e.label), h(nmap.get(e.target, e.target)), h(e.confidence), h(e.provider), h(e.citation), urltext(e.url), h(e.observed_at)]) for e in edges)
    source_rows = ''.join(row([h(s.title), h(s.citation), urltext(s.url), h(s.notes), h(s.observed_at)]) for s in sources)
    capture_rows = ''.join(row([h(c.title), h(c.media_type), h(c.content_bytes), h(c.content_sha256), h(c.source_id), h(c.created_at.isoformat())]) for c in captures)
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{h(project.title)} — Atlas case report</title>
<style>body{{font:14px/1.6 system-ui,Arial;color:#1b2430;max-width:1160px;margin:36px auto;padding:0 28px}}
header{{border-bottom:3px solid #163c4e;padding-bottom:20px}}h1{{font-size:28px;margin:5px 0}}h2{{margin-top:36px}}
.meta{{color:#566677}}.metric{{display:inline-block;margin:15px 24px 10px 0}}.metric b{{font-size:24px;display:block}}
table{{width:100%;border-collapse:collapse;overflow-wrap:anywhere;font-size:12px}}th,td{{text-align:left;padding:8px;border-bottom:1px solid #d8e0e6;vertical-align:top}}th{{background:#edf3f5}}
.warning{{border-left:3px solid #af7431;padding:11px 15px;background:#faf5e8}}a{{color:#005c88}}@media print{{body{{margin:0;max-width:none}}thead{{display:table-header-group}}tr{{break-inside:avoid}}}}</style></head>
<body><header><div class="meta">ATLAS RESEARCH / CASE REPORT</div><h1>{h(project.title)}</h1>
<div class="meta">Project: {h(project.id)} · Revision: {project.version} · Generated (UTC): {h(generated)}</div></header>
<div class="metric"><b>{len(nodes)}</b>Entities</div><div class="metric"><b>{len(edges)}</b>Relationships</div>
<div class="metric"><b>{summary['sourceCoveragePercent']}%</b>Source coverage</div><div class="metric"><b>{len(sources)}</b>Case sources</div>
<p class="warning"><strong>Interpretation:</strong> Coverage indicates that a source was recorded, not that the underlying claim has been verified. Shared infrastructure or usernames do not independently establish identity or ownership. This report is a snapshot of the currently saved graph.</p>
<h2>Entity register</h2><table><thead><tr><th>Label</th><th>Type</th><th>Description</th><th>Citation</th><th>URL</th></tr></thead><tbody>{node_rows}</tbody></table>
<h2>Relationship evidence</h2><table><thead><tr><th>From</th><th>Relationship</th><th>To</th><th>Confidence</th><th>Provider</th><th>Citation</th><th>Source URL</th><th>Observed</th></tr></thead><tbody>{edge_rows}</tbody></table>
<h2>Case source register</h2><table><thead><tr><th>Source</th><th>Reference</th><th>URL</th><th>Notes</th><th>Observed</th></tr></thead><tbody>{source_rows}</tbody></table>
<h2>Preserved evidence (Atlas vault)</h2><p class="meta">{len(captures)} analyst-supplied capture(s). SHA-256 checks Atlas-stored bytes, not the external publisher or a trusted time.</p><table><thead><tr><th>Title</th><th>Format</th><th>Bytes</th><th>SHA-256</th><th>Linked source ID</th><th>Received (UTC)</th></tr></thead><tbody>{capture_rows}</tbody></table>
<footer><p class="meta">Generated locally by Atlas Research. Verify original sources before publication or external attribution.</p></footer></body></html>'''
    return {'title': project.title, 'projectId': project.id, 'version': project.version,
            'generatedAt': generated, 'summary': summary, 'html': html}
