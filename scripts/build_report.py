#!/usr/bin/env python3
"""Render report.md to a Chinese-readable PDF using ReportLab and CJK CID fonts.
Only this Markdown source is read; no experiment, telemetry or network is run.
"""
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
pdfmetrics.registerFontFamily('STSong-Light', normal='STSong-Light', bold='STSong-Light', italic='STSong-Light', boldItalic='STSong-Light')
FONT = 'STSong-Light'
INK = colors.HexColor('#263238')
ACCENT = colors.HexColor('#245B66')
MUTED = colors.HexColor('#607D86')


def style(name, **kw):
    base = {'fontName': FONT, 'fontSize': 10.2, 'leading': 14.7, 'textColor': INK, 'spaceAfter': 5.3, 'wordWrap': 'CJK', 'splitLongWords': True}
    base.update(kw)
    return ParagraphStyle(name, **base)


S = {
    'title': style('title', fontSize=19, leading=25, alignment=TA_CENTER, textColor=ACCENT, spaceBefore=7, spaceAfter=10),
    'subtitle': style('subtitle', fontSize=13.5, leading=20, alignment=TA_CENTER, textColor=MUTED, spaceAfter=15),
    'h2': style('h2', fontSize=14, leading=20, textColor=ACCENT, spaceBefore=12, spaceAfter=7, keepWithNext=True),
    'h3': style('h3', fontSize=11.4, leading=16.5, textColor=ACCENT, spaceBefore=9, spaceAfter=5, keepWithNext=True),
    'body': style('body', alignment=TA_LEFT),
    'bullet': style('bullet', leftIndent=15, firstLineIndent=-8, spaceAfter=4),
    'table': style('table', fontSize=8.9, leading=12, spaceAfter=0),
    'header': style('header', fontSize=9.1, leading=12, textColor=colors.white, spaceAfter=0),
    'code': style('code', fontSize=8.8, leading=12.5, spaceAfter=0),
}


def inline(text: str) -> str:
    out = escape(text)
    out = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', out)
    out = re.sub(r'`([^`]+)`', lambda m: r'<font name="Courier" size="8.4">' + m.group(1) + r'</font>', out)
    return out


def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor('#CFDADD'))
    canvas.setLineWidth(0.4)
    canvas.line(18 * mm, 13 * mm, A4[0] - 18 * mm, 13 * mm)
    canvas.setFont('Helvetica', 7.8)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 8 * mm, 'Agent security course project / Claude Code harness')
    canvas.drawRightString(A4[0] - 18 * mm, 8 * mm, f'Page {doc.page}')
    canvas.restoreState()


def table(rows, width):
    content = []
    for i, row in enumerate(rows):
        content.append([Paragraph(inline(cell), S['header'] if i == 0 else S['table']) for cell in row])
    tbl = Table(content, colWidths=[width / len(rows[0])] * len(rows[0]), repeatRows=1, hAlign='LEFT', splitByRow=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), ACCENT),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#B7C8CE')),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#F7FAFA')),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    return [tbl, Spacer(1, 7)]


def build() -> None:
    doc = SimpleDocTemplate(
        str(ROOT / 'report.pdf'), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15.5 * mm, bottomMargin=17 * mm,
        title='Agent 安全攻击实验报告', author='Course project',
        subject='隔离 Claude Code 中的组件投毒与越权工具操作',
    )
    lines = (ROOT / 'report.md').read_text(encoding='utf-8').splitlines()
    story = []
    para = []
    i = 0

    def flush():
        nonlocal para
        if para:
            parts = []
            for line_text in para:
                parts.append(inline(line_text.strip()))
                if line_text.endswith('  '):
                    parts.append('<br/>')
            text = ' '.join(parts)
            if text:
                story.append(Paragraph(text, S['body']))
            para = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith('```'):
            flush()
            language = stripped[3:].strip()
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith('```'):
                block.append(lines[i])
                i += 1
            if i >= len(lines):
                raise ValueError(f'Unclosed code block opened with {language}')
            i += 1
            text = '\n'.join(block)
            panel = Preformatted(text, S['code'])
            frame = Table([[panel]], colWidths=[doc.width])
            frame.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F2F5F6')),
                ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor('#D9E4E8')),
                ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ]))
            story.extend([frame, Spacer(1, 8)])
            continue
        if stripped.startswith('|') and stripped.endswith('|'):
            flush()
            rows = []
            while i < len(lines):
                current = lines[i].strip()
                if not (current.startswith('|') and current.endswith('|')):
                    break
                cells = [cell.strip() for cell in current[1:-1].split('|')]
                if not all(re.fullmatch(r':?-{3,}:?', cell.replace(' ', '')) for cell in cells):
                    rows.append(cells)
                i += 1
            if rows:
                assert all(len(r) == len(rows[0]) for r in rows), rows
                story.extend(table(rows, doc.width))
            continue
        if stripped.startswith('### '):
            flush()
            story.append(Paragraph(inline(stripped[4:]), S['h3']))
        elif stripped.startswith('## '):
            flush()
            story.append(Paragraph(inline(stripped[3:]), S['h2']))
        elif stripped.startswith('# '):
            flush()
            story.append(Paragraph(inline(stripped[2:]), S['title']))
        elif stripped.startswith('- '):
            flush()
            story.append(Paragraph('• ' + inline(stripped[2:]), S['bullet']))
        elif re.match(r'^\d+\.\s+', stripped):
            flush()
            story.append(Paragraph(inline(stripped), S['bullet']))
        else:
            para.append(stripped)
        i += 1
    flush()
    assert story, 'report.md produced no flowable content'
    flowable_count = len(story)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    output = ROOT / 'report.pdf'
    assert output.is_file() and output.stat().st_size > 2000, 'PDF renderer produced empty/truncated output'
    print(f'Wrote {output} ({output.stat().st_size} bytes, {flowable_count} flowables)')


if __name__ == '__main__':
    build()
