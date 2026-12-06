"""Professional invoice PDF generation (ReportLab)."""
from __future__ import annotations

import datetime as dt
import io
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

from .models import CompanySettings, Invoice
from .numwords import amount_in_words

BRAND = colors.HexColor("#01713E")
BRAND_DARK = colors.HexColor("#0B3D24")
BRAND_LIGHT = colors.HexColor("#E8F3EC")
GREY = colors.HexColor("#5F6B66")
RULE = colors.HexColor("#C9D6CF")

PAGE_W, PAGE_H = A4
MARGIN = 15 * mm
HEADER_H = 46 * mm
FOOTER_H = 16 * mm


def _esc(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _lines(text: str) -> str:
    return "<br/>".join(_esc(l) for l in (text or "").splitlines() if l.strip())


def fmt_money(value: Decimal, decimals: int) -> str:
    return f"{Decimal(value):,.{decimals}f}"


def fmt_rate(value: Decimal) -> str:
    v = Decimal(value).normalize()
    return f"{v:f}".rstrip("0").rstrip(".") if "." in f"{v:f}" else f"{v:f}"


def fmt_date(d: dt.date | None) -> str:
    return d.strftime("%d %b %Y") if d else ""


S = {
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.5, leading=11, textColor=colors.black),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=GREY),
    "label": ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=7.5, leading=10,
                            textColor=BRAND, spaceAfter=1),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10),
    "cell_b": ParagraphStyle("cell_b", fontName="Helvetica-Bold", fontSize=8, leading=10),
    "cell_r": ParagraphStyle("cell_r", fontName="Helvetica", fontSize=8, leading=10, alignment=TA_RIGHT),
    "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white),
    "th_r": ParagraphStyle("th_r", fontName="Helvetica-Bold", fontSize=7.5, leading=9,
                           textColor=colors.white, alignment=TA_RIGHT),
    "words": ParagraphStyle("words", fontName="Helvetica-Oblique", fontSize=8.5, leading=11),
    "left": ParagraphStyle("left", fontName="Helvetica", fontSize=8.5, leading=11, alignment=TA_LEFT),
}


def _logo_reader(settings: CompanySettings) -> ImageReader | None:
    try:
        # Only the billing company's own uploaded logo (Company Settings) is printed;
        # without one the header shows the company name alone.
        if settings.logo_png:
            return ImageReader(io.BytesIO(settings.logo_png))
    except Exception:  # noqa: BLE001 - a broken logo must never block invoicing
        return None
    return None


class _InvoiceDoc(BaseDocTemplate):
    def __init__(self, target, invoice: Invoice, settings: CompanySettings, **kw):
        super().__init__(target, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=MARGIN + HEADER_H, bottomMargin=MARGIN + FOOTER_H,
                         title=f"Invoice {invoice.number}", author=settings.company_name,
                         subject=f"Invoice {invoice.number} - {invoice.bill_to_name}", **kw)
        self.invoice = invoice
        self.settings = settings
        self.logo = _logo_reader(settings)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=self._decorate)])

    # Drawn on every page ------------------------------------------------------
    def _decorate(self, canv, doc):
        inv, st = self.invoice, self.settings
        canv.saveState()
        # top brand bar
        canv.setFillColor(BRAND)
        canv.rect(0, PAGE_H - 6 * mm, PAGE_W, 6 * mm, stroke=0, fill=1)

        top = PAGE_H - MARGIN
        x = MARGIN
        if self.logo is not None:
            iw, ih = self.logo.getSize()
            h = 30 * mm
            w = h * iw / ih
            canv.drawImage(self.logo, x, top - h, width=w, height=h, mask="auto",
                           preserveAspectRatio=True)
            x += w + 6 * mm
        canv.setFillColor(BRAND_DARK)
        canv.setFont("Helvetica-Bold", 15)
        canv.drawString(x, top - 6 * mm, st.company_name)
        canv.setFont("Helvetica", 8)
        canv.setFillColor(GREY)
        y = top - 11 * mm
        details = [l for l in (st.address or "").splitlines() if l.strip()]
        contact = "  |  ".join(v for v in (st.phone and f"Tel: {st.phone}", st.email, st.website) if v)
        if contact:
            details.append(contact)
        ids = "  |  ".join(v for v in (st.registration_no and f"Company Reg. No: {st.registration_no}",
                                       st.tax_id and f"Tax ID: {st.tax_id}") if v)
        if ids:
            details.append(ids)
        for line in details[:6]:
            canv.drawString(x, y, line)
            y -= 3.8 * mm

        # Title block on the right
        right = PAGE_W - MARGIN
        canv.setFillColor(BRAND)
        canv.setFont("Helvetica-Bold", 24)
        canv.drawRightString(right, top - 8 * mm, "INVOICE")
        meta = [("Invoice No.", inv.number), ("Invoice Date", fmt_date(inv.issue_date)),
                ("Due Date", fmt_date(inv.due_date)), ("Order No.", inv.order.number if inv.order else "")]
        if inv.customer_ref:
            meta.append(("Customer PO", inv.customer_ref))
        if inv.salesperson is not None:
            meta.append(("Sales Rep", inv.salesperson.full_name))
        y = top - 14 * mm
        for label, value in meta:
            canv.setFont("Helvetica", 8)
            canv.setFillColor(GREY)
            canv.drawRightString(right - 34 * mm, y, label)
            canv.setFont("Helvetica-Bold", 8.5)
            canv.setFillColor(colors.black)
            canv.drawRightString(right, y, value)
            y -= 4.2 * mm

        # separator under header
        canv.setStrokeColor(BRAND)
        canv.setLineWidth(1.2)
        sep_y = PAGE_H - MARGIN - HEADER_H + 4 * mm
        canv.line(MARGIN, sep_y, PAGE_W - MARGIN, sep_y)

        # footer
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.6)
        fy = MARGIN + FOOTER_H - 4 * mm
        canv.line(MARGIN, fy, PAGE_W - MARGIN, fy)
        canv.setFont("Helvetica", 7.5)
        canv.setFillColor(GREY)
        footer = st.invoice_footer or "Thank you for your business."
        canv.drawString(MARGIN, fy - 5 * mm, footer[:150])
        canv.drawRightString(PAGE_W - MARGIN, fy - 5 * mm, f"{inv.number}  |  Page {doc.page}")
        canv.setFillColor(BRAND)
        canv.rect(0, 0, PAGE_W, 3 * mm, stroke=0, fill=1)
        canv.restoreState()


def _party_box(title: str, body: str, width: float) -> Table:
    t = Table([[Paragraph(title, S["label"])], [Paragraph(body or "-", S["body"])]],
              colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.6, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def build_invoice_pdf(invoice: Invoice, settings: CompanySettings, target: str | Path | io.BytesIO,
                      copy_label: str = "") -> None:
    """Render ``invoice`` to ``target`` (file path or binary stream)."""
    dec = settings.currency_decimals
    cur = settings.currency_code
    doc = _InvoiceDoc(str(target) if isinstance(target, Path) else target, invoice, settings)
    W = doc.width
    story = []

    if copy_label:
        story.append(Paragraph(f'<font color="#5F6B66"><b>{_esc(copy_label)}</b></font>', S["body"]))
        story.append(Spacer(0, 2 * mm))

    # Bill to / Ship to ---------------------------------------------------------
    bill = f"<b>{_esc(invoice.bill_to_name)}</b>"
    if invoice.bill_to_address:
        bill += "<br/>" + _lines(invoice.bill_to_address)
    if invoice.bill_to_tax_id:
        bill += f"<br/>Tax ID: {_esc(invoice.bill_to_tax_id)}"
    cust = invoice.customer
    if cust is not None:
        extra = " | ".join(v for v in (cust.contact_person, cust.phone, cust.email) if v)
        if extra:
            bill += f'<br/><font color="#5F6B66">{_esc(extra)}</font>'
    ship = _lines(invoice.ship_to_address) or "Same as billing address"
    gap = 6 * mm
    half = (W - gap) / 2
    parties = Table([[_party_box("BILL TO", bill, half), "", _party_box("DELIVER TO", ship, half)]],
                    colWidths=[half, gap, half])
    parties.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [parties, Spacer(0, 6 * mm)]

    # Line items ------------------------------------------------------------------
    show_disc = any(l.discount_pct for l in invoice.lines)
    head = ["#", "Product", "Batch No.", "Expiry", "Qty", "Unit Price"]
    widths = [7 * mm, None, 22 * mm, 18 * mm, 14 * mm, 22 * mm]
    if show_disc:
        head.append("Disc %")
        widths.append(12 * mm)
    head += ["Tax %", f"Amount ({cur})"]
    widths += [12 * mm, 26 * mm]
    widths[1] = W - sum(w for w in widths if w)
    right_cols = set(range(4, len(head)))
    data = [[Paragraph(h, S["th_r"] if i in right_cols else S["th"]) for i, h in enumerate(head)]]
    for ln in invoice.lines:
        desc = f"<b>{_esc(ln.description)}</b><br/><font color='#5F6B66' size='7'>{_esc(ln.sku)}</font>"
        row = [Paragraph(str(ln.position), S["cell"]), Paragraph(desc, S["cell"]),
               Paragraph(_esc(ln.batch_no), S["cell"]),
               Paragraph(ln.expiry_date.strftime("%b %Y") if ln.expiry_date else "", S["cell"]),
               Paragraph(f"{ln.quantity:,} {_esc(ln.unit)}", S["cell_r"]),
               Paragraph(fmt_money(ln.unit_price, dec), S["cell_r"])]
        if show_disc:
            row.append(Paragraph("FOC" if ln.discount_pct >= 100 else
                                 fmt_rate(ln.discount_pct) if ln.discount_pct else "-", S["cell_r"]))
        # Line amount before the whole-invoice discount, which is shown in the totals.
        row += [Paragraph(fmt_rate(ln.tax_rate), S["cell_r"]),
                Paragraph(fmt_money(ln.net_amount + (ln.extra_discount or 0), dec), S["cell_r"])]
        data.append(row)
    items = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for r in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F6FAF7")))
    items.setStyle(TableStyle(style))
    story += [items, Spacer(0, 5 * mm)]

    # Totals + notes ----------------------------------------------------------------
    net = invoice.subtotal - invoice.discount_total
    totals = [("Subtotal", invoice.subtotal)]
    extra = invoice.extra_discount or Decimal(0)
    line_disc = invoice.discount_total - extra
    reason = f" ({_esc(invoice.discount_reason)})" if invoice.discount_reason else ""
    if line_disc:
        totals.append(("Line discounts" + (reason if not extra else ""), -line_disc))
    if extra:
        totals.append(("Invoice discount" + reason, -extra))
    if invoice.discount_total:
        totals.append(("Net amount", net))
    # tax breakdown by rate
    by_rate: dict[Decimal, list[Decimal]] = {}
    for ln in invoice.lines:
        b = by_rate.setdefault(Decimal(ln.tax_rate), [Decimal(0), Decimal(0)])
        b[0] += ln.net_amount
        b[1] += ln.tax_amount
    for rate in sorted(by_rate):
        if rate:
            totals.append((f"Commercial Tax {fmt_rate(rate)}%", by_rate[rate][1]))
    if not any(by_rate) or all(r == 0 for r in by_rate):
        totals.append(("Commercial Tax", Decimal(0)))
    tot_rows = [[Paragraph(l, S["left"]), Paragraph(fmt_money(v, dec), S["cell_r"])] for l, v in totals]
    tot_rows.append([Paragraph(f"<b>TOTAL ({cur})</b>", S["left"]),
                     Paragraph(f"<b>{fmt_money(invoice.total, dec)}</b>", S["cell_r"])])
    grand_idx = len(tot_rows) - 1
    if invoice.amount_paid:
        tot_rows.append([Paragraph("Amount paid", S["left"]),
                         Paragraph(fmt_money(-invoice.amount_paid, dec), S["cell_r"])])
        tot_rows.append([Paragraph(f"<b>BALANCE DUE ({cur})</b>", S["left"]),
                         Paragraph(f"<b>{fmt_money(invoice.balance, dec)}</b>", S["cell_r"])])
    tw = 78 * mm
    tot_tbl = Table(tot_rows, colWidths=[tw - 32 * mm, 32 * mm])
    tstyle = [
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, grand_idx - 1), 0.4, RULE),
        ("BACKGROUND", (0, grand_idx), (-1, grand_idx), BRAND_LIGHT),
        ("LINEABOVE", (0, grand_idx), (-1, grand_idx), 1.2, BRAND),
        ("LINEBELOW", (0, grand_idx), (-1, grand_idx), 1.2, BRAND),
    ]
    if invoice.amount_paid:
        tstyle.append(("BACKGROUND", (0, -1), (-1, -1), BRAND_LIGHT))
    tot_tbl.setStyle(TableStyle(tstyle))

    left_w = W - tw - 8 * mm
    terms_days = (invoice.due_date - invoice.issue_date).days
    left = [Paragraph("AMOUNT IN WORDS", S["label"]),
            Paragraph(_esc(amount_in_words(invoice.total, cur, dec)), S["words"]),
            Spacer(0, 4 * mm),
            Paragraph("PAYMENT TERMS", S["label"]),
            Paragraph(f"Net {terms_days} days. Please pay by <b>{fmt_date(invoice.due_date)}</b> "
                      f"quoting invoice number <b>{_esc(invoice.number)}</b>.", S["body"])]
    if settings.bank_details:
        left += [Spacer(0, 4 * mm), Paragraph("BANK DETAILS", S["label"]),
                 Paragraph(_lines(settings.bank_details), S["body"])]
    if invoice.notes:
        left += [Spacer(0, 4 * mm), Paragraph("NOTES", S["label"]),
                 Paragraph(_lines(invoice.notes), S["body"])]
    bottom = Table([[left, "", tot_tbl]], colWidths=[left_w, 8 * mm, tw])
    bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(KeepTogether([bottom]))

    # Signatures ----------------------------------------------------------------------
    sig_w = (W - 20 * mm) / 2
    sig = Table([
        ["", "", ""],
        [Paragraph(f"Authorised signature<br/><font color='#5F6B66'>For {_esc(settings.company_name)}</font>",
                   S["small"]), "",
         Paragraph("Goods received in good condition<br/><font color='#5F6B66'>Customer name, signature &amp; stamp</font>",
                   S["small"])],
    ], colWidths=[sig_w, 20 * mm, sig_w], rowHeights=[16 * mm, None])
    sig.setStyle(TableStyle([("LINEBELOW", (0, 0), (0, 0), 0.6, GREY),
                             ("LINEBELOW", (2, 0), (2, 0), 0.6, GREY),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(KeepTogether([Spacer(0, 8 * mm), sig]))
    doc.build(story)


def invoice_pdf_bytes(invoice: Invoice, settings: CompanySettings, copy_label: str = "") -> bytes:
    buf = io.BytesIO()
    build_invoice_pdf(invoice, settings, buf, copy_label)
    return buf.getvalue()
