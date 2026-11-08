"""v0.32.2: print-ready, offline PDF from an immutable Atlas briefing edition.

No third-party requests, browser renderers, remote fonts, document uploads or
model-generated assertions. The stored edition is verified before rendering;
PDF bytes are an unsigned presentation of that verified Atlas snapshot.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from . import intelligence_briefings

NAVY = colors.HexColor('#142E42')
BLUE = colors.HexColor('#166B88')
TEAL = colors.HexColor('#0A8094')
MUTED = colors.HexColor('#526A78')
PALE = colors.HexColor('#EEF6F8')
RULE = colors.HexColor('#CFDFE6')
AMBER = colors.HexColor('#986928')


def _fonts() -> tuple[str, str]:
    """Use fonts bundled with ReportLab, avoiding machine-dependent system fonts."""
    if 'AtlasVera' not in pdfmetrics.getRegisteredFontNames():
        fontdir = Path(__import__('reportlab').__file__).parent / 'fonts'
        pdfmetrics.registerFont(TTFont('AtlasVera', str(fontdir / 'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('AtlasVeraBold', str(fontdir / 'VeraBd.ttf')))
        pdfmetrics.registerFontFamily('AtlasVera', normal='AtlasVera', bold='AtlasVeraBold')
    return 'AtlasVera', 'AtlasVeraBold'


def _safe(value: object) -> str:
    """Escape untrusted analyst text for ReportLab Paragraph's XML subset."""
    return escape(str(value if value is not None else ''), quote=True)


def _narrative(text: object) -> str:
    return _safe(text).replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br/>')


def _styles() -> dict[str, ParagraphStyle]:
    regular, bold = _fonts()
    base = dict(fontName=regular, textColor=NAVY, leading=15, spaceAfter=8,
                allowWidows=0, allowOrphans=0, splitLongWords=1)
    return {
        'body': ParagraphStyle('AtlasBody', fontSize=9.2, **base),
        'small': ParagraphStyle('AtlasSmall', fontSize=7.8, leading=12, spaceAfter=5,
                                fontName=regular, textColor=MUTED, splitLongWords=1),
        'eyebrow': ParagraphStyle('AtlasEyebrow', fontSize=9, leading=13, fontName=bold,
                                  textColor=TEAL, tracking=1.2, spaceAfter=10),
        'title': ParagraphStyle('AtlasTitle', fontSize=27, leading=35, fontName=bold,
                                textColor=NAVY, spaceAfter=18, splitLongWords=1),
        'h1': ParagraphStyle('AtlasH1', fontSize=14, leading=19, fontName=bold,
                             textColor=BLUE, spaceBefore=14, spaceAfter=10, keepWithNext=True),
        'h2': ParagraphStyle('AtlasH2', fontSize=10, leading=15, fontName=bold,
                             textColor=NAVY, spaceBefore=12, spaceAfter=6, keepWithNext=True),
        'highlight': ParagraphStyle('AtlasHighlight', fontSize=9.2, leading=15,
                                   fontName=regular, textColor=NAVY, spaceAfter=8),
        'toc': ParagraphStyle('AtlasTOC', fontSize=10, leading=17, fontName=regular,
                              textColor=NAVY, leftIndent=10, firstLineIndent=-10),
    }


class _EditionDoc(BaseDocTemplate):
    def __init__(self, stream: BytesIO, header: dict, **kwargs):
        super().__init__(stream, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                         topMargin=22 * mm, bottomMargin=21 * mm, invariant=1,
                         title=str(header['title'])[:140], author='Atlas Research',
                         subject='Immutable intelligence briefing export', **kwargs)
        self.header = header
        self.heading_index = 0
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height,
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id='AtlasPages', frames=frame,
                                            onPage=self._decorate_page)])

    def _decorate_page(self, canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(BLUE)
        canvas.rect(0, height - 6 * mm, width, 6 * mm, stroke=0, fill=1)
        canvas.setStrokeColor(RULE)
        canvas.line(20 * mm, 17 * mm, width - 20 * mm, 17 * mm)
        canvas.setFont('AtlasVeraBold', 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 12.5 * mm, 'ATLAS RESEARCH  /  IMMUTABLE BRIEFING EDITION')
        canvas.setFont('AtlasVera', 7.5)
        canvas.drawRightString(width - 20 * mm, 12.5 * mm, f'Page {doc.page}')
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if not isinstance(flowable, Paragraph) or not hasattr(flowable, '_atlas_heading'):
            return
        label, level, key = flowable._atlas_heading
        self.canv.bookmarkPage(key)
        self.notify('TOCEntry', (level, label, self.page, key))


def _heading(title: str, key: str, styles: dict, level: int = 0) -> Paragraph:
    paragraph = Paragraph(_safe(title), styles['h1' if level == 0 else 'h2'])
    paragraph._atlas_heading = (title, level, key)
    return paragraph


def _source_catalog(snapshot: dict) -> dict[str, tuple[int, dict]]:
    sources = snapshot.get('sources')
    if not isinstance(sources, list) or len(sources) > 100:
        raise HTTPException(409, 'Issued briefing source register is invalid')
    catalog: dict[str, tuple[int, dict]] = {}
    for i, source in enumerate(sources, start=1):
        if not isinstance(source, dict) or not isinstance(source.get('ref'), str):
            raise HTTPException(409, 'Issued briefing source register is invalid')
        ref = source['ref']
        if ref in catalog:
            raise HTTPException(409, 'Issued briefing has duplicate source references')
        catalog[ref] = (i, source)
    for finding in snapshot.get('findings', []):
        if not isinstance(finding, dict):
            raise HTTPException(409, 'Issued briefing findings are invalid')
        if any(ref not in catalog for ref in finding.get('sourceRefs', [])):
            raise HTTPException(409, 'Issued briefing references an absent frozen source')
    return catalog


def render_edition(edition: dict) -> bytes:
    """Render only trusted structures populated by get_edition(); no I/O except memory."""
    snapshot = edition['snapshot']
    if snapshot.get('schema') not in {
        'atlas-intelligence-briefing/v1', 'atlas-intelligence-briefing/v2'
    }:
        raise HTTPException(409, 'Unsupported stored briefing snapshot version')
    catalog = _source_catalog(snapshot)
    styles = _styles()
    stream = BytesIO()
    doc = _EditionDoc(stream, edition)
    body: list = []
    p = lambda text, style='body': Paragraph(_narrative(text), styles[style])
    body.append(Spacer(1, 25 * mm))
    body.append(Paragraph('ATLAS RESEARCH  /  INTELLIGENCE REPORT', styles['eyebrow']))
    body.append(p(snapshot['title'], 'title'))
    body.append(p('Frozen analyst edition  |  Evidence-linked findings  |  Offline export', 'small'))
    body.append(Spacer(1, 8 * mm))
    header_rows = [
        ('INVESTIGATION', snapshot['projectTitle']),
        ('CASE IDENTIFIER', snapshot['projectId']),
        ('GRAPH REVISION', str(snapshot['projectVersion'])),
        ('ISSUED', edition['issuedAt']),
        ('ANALYST IDENTIFIER', edition['issuedBy']),
        ('EDITION', edition['id']),
        ('FRAMEWORK', (snapshot.get('template') or {}).get('name', 'Classic briefing')),
    ]
    table = Table([[p(k, 'small'), p(v)] for k, v in header_rows], colWidths=[43 * mm, 123 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), PALE),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LINEBELOW', (0, -1), (-1, -1), .6, RULE),
    ]))
    body.append(table)
    body.append(Spacer(1, 8 * mm))
    body.append(p('Edition snapshot SHA-256:', 'small'))
    body.append(p(edition['sha256'], 'small'))
    body.append(p('The digest identifies Atlas-stored edition bytes; the PDF is not independently signed, '
                  'and its contents do not certify external claims.', 'small'))

    body.append(PageBreak())
    body.append(Paragraph('CONTENTS', styles['eyebrow']))
    toc = TableOfContents()
    toc.levelStyles = [styles['toc'], styles['toc']]
    toc.dotsMinLevel = 0
    body.append(toc)
    body.append(Spacer(1, 7 * mm))
    body.append(p('Citation numbers refer to the frozen source register in Appendix A. '
                  'All findings are analyst interpretations, not automatically verified facts.', 'small'))
    body.append(PageBreak())

    body.append(_heading('Executive summary', 'summary', styles))
    body.append(p(snapshot['executiveSummary']))

    body.append(_heading('Evidence-linked analyst findings', 'findings', styles))
    for index, finding in enumerate(snapshot['findings'], start=1):
        numbers = [catalog[ref][0] for ref in finding['sourceRefs']]
        citation = ', '.join(f'[{n}]' for n in numbers)
        body.append(_heading(f'Finding {index} · {finding["confidence"].upper()} confidence',
                             f'finding-{index}', styles, level=1))
        body.append(p(finding['statement']))
        body.append(p('Frozen source citations: ' + citation + '  ·  ' + ', '.join(finding['sourceRefs']), 'small'))

    sections = snapshot.get('reportSections') or []
    if sections:
        body.append(_heading('Structured analysis', 'analysis', styles))
        for index, section in enumerate(sections, start=1):
            body.append(_heading(str(section['title']), f'section-{index}', styles, level=1))
            body.append(p(section['body']))

    body.append(_heading('Analytical limitations', 'limitations', styles))
    body.append(p(snapshot['analyticalLimitations']))

    body.append(PageBreak())
    body.append(_heading('Appendix A — Source and provenance register', 'sources', styles))
    body.append(p('Citation numbers remain fixed to this issued edition; original sources and their '
                  'authenticity may change after issuance.', 'small'))
    for number, source in catalog.values():
        meta = source.get('metadata') or {}
        body.append(_heading(f'[{number}] {source.get("label", source["ref"])}',
                             f'source-{number}', styles, level=1))
        for label, text in (
            ('Reference', source['ref']),
            ('Recorded assessment', source.get('assessment', 'not specified')),
            ('Stored integrity SHA-256', source.get('integritySha256', 'not recorded')),
            ('Original citation', meta.get('citation')),
            ('Source URL', meta.get('sourceUrl') or meta.get('url')),
            ('Observed', meta.get('observedAt')),
            ('Independent reference', meta.get('independentSourceUrl')),
            ('Verification note', meta.get('verificationNote')),
            ('Capture content SHA-256', meta.get('contentSha256')),
        ):
            if text:
                body.append(Paragraph('<b>' + _safe(label) + ':</b> ' + _narrative(text), styles['small']))
        body.append(Spacer(1, 2 * mm))

    body.append(_heading('Appendix B — Integrity and methodology', 'integrity', styles))
    for label, val in (
        ('Snapshot schema', snapshot['schema']), ('Investigation', snapshot['projectId']),
        ('Graph revision at issuance', snapshot['projectVersion']),
        ('Issued edition', edition['id']), ('Issued by', edition['issuedBy']),
        ('Issuance date', edition['issuedAt']),
        ('Immutable edition SHA-256', edition['sha256']),
        ('Evidence references in source register', len(catalog)),
    ):
        body.append(Paragraph('<b>' + _safe(label) + ':</b> ' + _safe(val), styles['small']))
    if snapshot.get('template'):
        body.append(Paragraph('<b>Frozen template SHA-256:</b> ' +
                              _safe(snapshot['template']['sha256']), styles['small']))
    review = snapshot.get('publicationReview')
    if review:
        body.append(_heading('Appendix C — Independent publication review', 'review', styles))
        for label, value in (
            ('Review protocol', review['policy']),
            ('Review draft identifier', review['draftId']),
            ('Independent reviewer', review['approvedBy']),
            ('Approval timestamp', review['approvedAt']),
            ('Approved preview SHA-256', review['originalPreviewSha256']),
        ):
            body.append(Paragraph('<b>' + _safe(label) + ':</b> ' + _safe(value), styles['small']))
    body.append(Spacer(1, 4 * mm))
    body.append(Paragraph('METHODOLOGY / IMPORTANT CAUTION', styles['eyebrow']))
    body.append(p(snapshot['disclaimer']))
    body.append(p('This PDF was generated from an immutable Atlas briefing edition. It is not a '
                  'digital signature or a notarized record. Corrections require issuing a new edition.'))
    # multiBuild resolves the table of contents against actual pagination.
    doc.multiBuild(body, maxPasses=5)
    return stream.getvalue()


def export_edition(db: Session, project_id: str, edition_id: str) -> tuple[dict, bytes]:
    """Reuse existing edition integrity + investigation-scoping checks."""
    edition = intelligence_briefings.get_edition(db, project_id, edition_id)
    return edition, render_edition(edition)
