"""Shared page layout for the PDF guides (tools/make_user_guide.py, tools/make_deployment_guide.py).

A guide script calls the helpers below (part, h1, p, steps, table, ...), which add to ``story``,
then ``build()``.
"""
from __future__ import annotations

import datetime as dt
import io
import sys
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, ListFlowable, ListItem, PageBreak,
                                Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ecl_inventory.config import APP_VERSION  # noqa: E402

IMAGES = [ROOT / "build" / "guide"]     # folder of screenshots used by img()

GREEN = colors.HexColor("#01713E")
DARK = colors.HexColor("#0B3D24")
GREY = colors.HexColor("#5F6B66")
TIP_BG = colors.HexColor("#EAF5EE")
WARN_BG = colors.HexColor("#FFF4D6")
W = A4[0] - 40 * mm                     # text width

base = ParagraphStyle("base", fontName="Helvetica", fontSize=10, leading=14.5, spaceAfter=5)
S = {
    "title": ParagraphStyle("title", base, fontName="Helvetica-Bold", fontSize=28, leading=34,
                            textColor=DARK, alignment=TA_CENTER),
    "sub": ParagraphStyle("sub", base, fontSize=13, leading=18, textColor=GREY, alignment=TA_CENTER),
    "part": ParagraphStyle("part", base, fontName="Helvetica-Bold", fontSize=20, leading=26,
                           textColor=GREEN, spaceBefore=4, spaceAfter=10),
    "h1": ParagraphStyle("h1", base, fontName="Helvetica-Bold", fontSize=15, leading=20,
                         textColor=DARK, spaceBefore=12, spaceAfter=6),
    "h2": ParagraphStyle("h2", base, fontName="Helvetica-Bold", fontSize=11.5, leading=16,
                         textColor=GREEN, spaceBefore=8, spaceAfter=3),
    "p": base,
    "small": ParagraphStyle("small", base, fontSize=8.5, leading=12, textColor=GREY),
    "cell": ParagraphStyle("cell", base, fontSize=9, leading=12, spaceAfter=0),
    "cellb": ParagraphStyle("cellb", base, fontName="Helvetica-Bold", fontSize=9, leading=12,
                            spaceAfter=0, textColor=colors.white),
    "toc1": ParagraphStyle("toc1", base, fontName="Helvetica-Bold", fontSize=10.5, leading=13,
                           leftIndent=0, spaceBefore=3, spaceAfter=0, textColor=DARK),
    "toc2": ParagraphStyle("toc2", base, fontSize=9.5, leading=11.5, leftIndent=14, spaceAfter=0),
}


class Doc(SimpleDocTemplate):
    def afterFlowable(self, f):  # noqa: N802 - feeds the table of contents
        if isinstance(f, Paragraph) and getattr(f, "toc_level", None) is not None:
            key = f"h{id(f)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(f.getPlainText(), key, level=f.toc_level)
            self.notify("TOCEntry", (f.toc_level, f.getPlainText(), self.page, key))


story: list = []


def part(text):
    story.append(PageBreak())
    para = Paragraph(text, S["part"])
    para.toc_level = 0
    story.append(para)


def h1(text):
    story.append(CondPageBreak(60 * mm))
    para = Paragraph(text, S["h1"])
    para.toc_level = 1
    story.append(para)


def h2(text):
    story.append(CondPageBreak(30 * mm))
    story.append(Paragraph(text, S["h2"]))


def p(text):
    story.append(Paragraph(text, S["p"]))


def steps(items, bullet=False, start=1):
    story.append(ListFlowable(
        [ListItem(Paragraph(t, S["p"]), leftIndent=16) for t in items],
        bulletType="bullet" if bullet else "1", start=None if bullet else start,
        bulletFontName="Helvetica-Bold", bulletColor=GREEN, leftIndent=16,
        bulletFontSize=10 if not bullet else 8))


def box(text, warn=False):
    t = Table([[Paragraph(text, S["cell"])]], colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WARN_BG if warn else TIP_BG),
        ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor("#E0A800") if warn else GREEN),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(Spacer(1, 3))
    story.append(t)
    story.append(Spacer(1, 6))


def tip(text):
    box(f"<b>Tip:</b> {text}")


def note(text):
    box(f"<b>Important:</b> {text}", warn=True)


def img(name, width_mm=170, caption=None):
    path = IMAGES[0] / f"{name}.png"
    if not path.exists():
        p(f"<i>[screenshot {name} missing]</i>")
        return
    im = PILImage.open(path).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True)
    buf.seek(0)
    w = min(width_mm * mm, W)
    h = w * im.height / im.width
    if h > 150 * mm:
        h = 150 * mm
        w = h * im.width / im.height
    pic = Image(buf, width=w, height=h)
    pic.hAlign = "CENTER"
    frame = Table([[pic]], colWidths=[w + 2])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9D3CE")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    parts = [Spacer(1, 4), frame]
    if caption:
        parts.append(Paragraph(caption, ParagraphStyle("cap", S["small"], alignment=TA_CENTER)))
    parts.append(Spacer(1, 8))
    story.append(KeepTogether(parts))


def table(rows, widths, header=True):
    data = [[Paragraph(str(c), S["cellb"] if header and i == 0 else S["cell"]) for c in r]
            for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3CE")),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), GREEN))
    for i in range(1 + header, len(rows), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F4F7F5")))
    t.setStyle(TableStyle(style))
    story.append(Spacer(1, 3))
    story.append(t)
    story.append(Spacer(1, 8))


def cover(title, subtitle, line):
    """Title page followed by the table of contents."""
    story.append(Spacer(1, 45 * mm))
    logo = ROOT / "ecl_inventory" / "assets" / "logo.png"
    if logo.exists():
        li = Image(str(logo), width=30 * mm, height=30 * mm * 540 / 305)
        li.hAlign = "CENTER"
        story.extend([li, Spacer(1, 10 * mm)])
    story.extend([
        Paragraph("Inventory &amp; Orders", S["title"]), Spacer(1, 4),
        Paragraph("and EOS Dashboard", S["sub"]), Spacer(1, 10 * mm),
        Paragraph(f"<b>{title}</b>", ParagraphStyle("ug", S["sub"], fontSize=18, textColor=DARK)),
        Spacer(1, 4), Paragraph(subtitle, S["sub"]), Spacer(1, 40 * mm),
        Paragraph(f"{line}<br/>App version {APP_VERSION} · {dt.date.today():%B %Y}", S["sub"]),
        PageBreak(), Paragraph("Contents", S["part"])])
    toc = TableOfContents()
    toc.levelStyles = [S["toc1"], S["toc2"]]
    toc.dotsMinLevel = 1
    story.append(toc)


def build(out: Path, title: str, footer: str) -> None:
    def decorate(canv, doc):
        canv.saveState()
        canv.setFillColor(GREEN)
        if doc.page == 1:
            canv.rect(0, A4[1] - 8 * mm, A4[0], 8 * mm, stroke=0, fill=1)
        else:
            canv.rect(0, A4[1] - 4 * mm, A4[0], 4 * mm, stroke=0, fill=1)
            canv.setStrokeColor(colors.HexColor("#C9D3CE"))
            canv.line(20 * mm, 14 * mm, A4[0] - 20 * mm, 14 * mm)
            canv.setFont("Helvetica", 8)
            canv.setFillColor(GREY)
            canv.drawString(20 * mm, 9.5 * mm, footer)
            canv.drawRightString(A4[0] - 20 * mm, 9.5 * mm, f"Page {doc.page}")
        canv.restoreState()

    out.parent.mkdir(parents=True, exist_ok=True)
    doc = Doc(str(out), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
              bottomMargin=20 * mm, title=title, author="EOS Distribution")
    doc.multiBuild(story, onFirstPage=decorate, onLaterPages=decorate)
    print(f"Wrote {out}")
