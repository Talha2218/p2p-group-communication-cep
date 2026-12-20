"""Convert docs/REPORT.md into an editable Word file (docs/CEP_Report.docx) and a
PDF (docs/CEP_Report.pdf). Supports the Markdown used in the report: headings,
paragraphs, **bold**, *italic*, `code`, bullet/numbered lists, tables, code
blocks, images and <!-- pagebreak -->.

    python scripts/build_report.py
"""

import os
import re
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(PROJECT, "docs")
SRC = os.path.join(DOCS, "REPORT.md")


# ---- tiny Markdown parser -> list of blocks ------------------------------------------------
def parse(md: str) -> list[tuple]:
    blocks, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if line.strip() == "<!-- pagebreak -->":
            blocks.append(("pagebreak",))
        elif line.startswith("```"):
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(body)))
        elif m := re.match(r"^(#{1,6})\s+(.*)", line):
            blocks.append(("heading", len(m.group(1)), m.group(2).strip()))
        elif m := re.match(r"^!\[(.*?)\]\((.*?)\)", line.strip()):
            blocks.append(("image", m.group(1), os.path.normpath(os.path.join(DOCS, m.group(2)))))
        elif line.strip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows))
            continue
        elif re.match(r"^\s*([*-]|\d+\.)\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\s*([*-]|\d+\.)\s+", lines[i]):
                ordered = bool(re.match(r"^\s*\d+\.", lines[i]))
                items.append((ordered, re.sub(r"^\s*([*-]|\d+\.)\s+", "", lines[i])))
                i += 1
            blocks.append(("list", items))
            continue
        elif line.strip():
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||```|!\[|\s*([*-]|\d+\.)\s)", lines[i]):
                para.append(lines[i].strip())
                i += 1
            blocks.append(("para", " ".join(para)))
            continue
        i += 1
    return blocks


INLINE = re.compile(r"(\*\*.+?\*\*|`.+?`|\*[^*]+?\*)")


def runs(text: str) -> list[tuple[str, str]]:
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**"):
            out.append(("b", part[2:-2]))
        elif part.startswith("`"):
            out.append(("c", part[1:-1]))
        elif part.startswith("*") and len(part) > 2:
            out.append(("i", part[1:-1]))
        else:
            out.append(("", part))
    return out


# ---- Word ----------------------------------------------------------------------------------
def build_docx(blocks, path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    def add_runs(par, text):
        for kind, t in runs(text):
            r = par.add_run(t)
            r.bold = kind == "b"
            r.italic = kind == "i"
            if kind == "c":
                r.font.name = "Consolas"
                r.font.size = Pt(9.5)

    first = True
    for b in blocks:
        if b[0] == "heading":
            level = 0 if first and b[1] == 1 else min(b[1], 3)
            h = doc.add_heading(b[2], level=level)
            if first:
                h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            first = False
        elif b[0] == "para":
            p = doc.add_paragraph()
            add_runs(p, b[1])
            if b[1].startswith("**") and len(blocks) and first is False and "NUST" in b[1] or "College" in b[1][:12] \
                    or "Department" in b[1][:14] or "Course" in b[1][:10]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif b[0] == "list":
            for ordered, text in b[1]:
                add_runs(doc.add_paragraph(style="List Number" if ordered else "List Bullet"), text)
        elif b[0] == "table":
            rows = b[1]
            width = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=width)
            table.style = "Light Grid Accent 1"
            for r, row in enumerate(rows):
                for c in range(width):
                    cell = table.cell(r, c)
                    cell.text = ""
                    add_runs(cell.paragraphs[0], row[c] if c < len(row) else "")
                    for run in cell.paragraphs[0].runs:
                        run.font.size = Pt(9)
                        if r == 0:
                            run.bold = True
            doc.add_paragraph()
        elif b[0] == "code":
            p = doc.add_paragraph()
            r = p.add_run(b[1])
            r.font.name = "Consolas"
            r.font.size = Pt(9)
        elif b[0] == "image":
            if os.path.exists(b[2]):
                doc.add_picture(b[2], width=Inches(6.3))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap = doc.add_paragraph(b[1])
                cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap.runs[0].italic = True
            else:
                doc.add_paragraph(f"[missing image: {b[2]}]")
        elif b[0] == "pagebreak":
            doc.add_page_break()
    doc.save(path)


# ---- PDF -----------------------------------------------------------------------------------
def build_pdf(blocks, path):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (Image, ListFlowable, ListItem, PageBreak, Paragraph, Preformatted,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)

    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=10, leading=13.5)
    cell = ParagraphStyle("cell", parent=body, fontSize=8, leading=10)
    title = ParagraphStyle("title", parent=ss["Title"], fontSize=20, leading=24)
    center = ParagraphStyle("center", parent=body, alignment=TA_CENTER, fontSize=12, leading=16)
    code = ParagraphStyle("code", parent=ss["Code"], fontSize=7.5, leading=9)

    def html(text):
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        out = []
        for kind, t in runs(text):
            out.append({"b": f"<b>{t}</b>", "i": f"<i>{t}</i>", "c": f"<font face='Courier'>{t}</font>"}.get(kind, t))
        return "".join(out)

    story, first = [], True
    for b in blocks:
        if b[0] == "heading":
            style = title if first else ss[f"Heading{min(b[1], 3) if b[1] > 1 else 1}"]
            story.append(Paragraph(html(b[2]), style))
            first = False
        elif b[0] == "para":
            centred = any(b[1].startswith(f"**{w}") for w in ("National", "College", "Department", "Course"))
            story.append(Paragraph(html(b[1]), center if centred else body))
            story.append(Spacer(1, 4))
        elif b[0] == "list":
            items = [ListItem(Paragraph(html(t), body)) for _, t in b[1]]
            story.append(ListFlowable(items, bulletType="1" if b[1][0][0] else "bullet", leftIndent=14))
        elif b[0] == "table":
            rows = b[1]
            width = max(len(r) for r in rows)
            data = [[Paragraph(html(r[c] if c < len(r) else ""), cell) for c in range(width)] for r in rows]
            t = Table(data, repeatRows=1, colWidths=[(A4[0] - 3.6 * cm) / width] * width)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dbeafe")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [t, Spacer(1, 8)]
        elif b[0] == "code":
            story.append(Preformatted(b[1], code))
        elif b[0] == "image" and os.path.exists(b[2]):
            from reportlab.lib.utils import ImageReader
            iw, ih = ImageReader(b[2]).getSize()
            w = A4[0] - 4 * cm
            story += [Image(b[2], width=w, height=w * ih / iw), Paragraph(f"<i>{html(b[1])}</i>", center), Spacer(1, 6)]
        elif b[0] == "pagebreak":
            story.append(PageBreak())

    def footer(canvas, doc_):
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(A4[0] - 1.8 * cm, 1.2 * cm, f"P2PGCP CEP Report - page {doc_.page}")

    SimpleDocTemplate(path, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm,
                      bottomMargin=1.8 * cm, title="P2P Group Communication CEP Report").build(
        story, onFirstPage=footer, onLaterPages=footer)


def main() -> None:
    with open(SRC, encoding="utf-8") as handle:
        blocks = parse(handle.read())
    docx_path = os.path.join(DOCS, "CEP_Report.docx")
    pdf_path = os.path.join(DOCS, "CEP_Report.pdf")
    try:
        build_docx(blocks, docx_path)
        print("wrote", docx_path)
    except ImportError:
        print("python-docx not installed: pip install python-docx", file=sys.stderr)
    try:
        build_pdf(blocks, pdf_path)
        print("wrote", pdf_path)
    except ImportError:
        print("reportlab not installed: pip install reportlab", file=sys.stderr)


if __name__ == "__main__":
    main()
