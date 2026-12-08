"""Professional invoice PDF generation (ReportLab)."""
from __future__ import annotations

import datetime as dt
import io
import re
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

from .config import resource_path
from .models import CompanySettings, Invoice
from .numwords import amount_in_burmese, amount_in_words

BRAND = colors.HexColor("#01713E")
BRAND_DARK = colors.HexColor("#0B3D24")
BRAND_LIGHT = colors.HexColor("#E8F3EC")
GREY = colors.HexColor("#5F6B66")
RULE = colors.HexColor("#C9D6CF")

PAGE_W, PAGE_H = A4
MARGIN = 15 * mm
HEADER_H = 42 * mm
FOOTER_H = 12 * mm


def _esc(text: str) -> str:
    """Escape text for a Paragraph; Burmese words in English text get the Myanmar font."""
    return _wrap_my((text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _lines(text: str) -> str:
    return "<br/>".join(_esc(l) for l in (text or "").splitlines() if l.strip())


def fmt_money(value: Decimal, decimals: int) -> str:
    return f"{Decimal(value):,.{decimals}f}"


def fmt_rate(value: Decimal) -> str:
    v = Decimal(value).normalize()
    return f"{v:f}".rstrip("0").rstrip(".") if "." in f"{v:f}" else f"{v:f}"


def fmt_date(d: dt.date | None) -> str:
    return d.strftime("%d %b %Y") if d else ""


# ---- Fonts ------------------------------------------------------------------------------------
# Burmese needs a Myanmar font with shaping (stacked consonants, vowel signs); Padauk (SIL Open
# Font Licence) is bundled. Helvetica stays for English text.
MY_FONT, MY_BOLD = "Padauk", "Padauk-Bold"
_fonts_ok: bool | None = None


def _myanmar_fonts() -> bool:
    global _fonts_ok
    if _fonts_ok is None:
        try:
            for name, file in ((MY_FONT, "Padauk-Regular.ttf"), (MY_BOLD, "Padauk-Bold.ttf")):
                if name not in pdfmetrics.getRegisteredFontNames():
                    try:
                        font = TTFont(name, str(resource_path("fonts", file)), shapable=True)
                    except TypeError:                       # older ReportLab: no shaping option
                        font = TTFont(name, str(resource_path("fonts", file)))
                    pdfmetrics.registerFont(font)
            pdfmetrics.registerFontFamily(MY_FONT, normal=MY_FONT, bold=MY_BOLD, italic=MY_FONT,
                                          boldItalic=MY_BOLD)
            _fonts_ok = True
        except Exception:  # noqa: BLE001 - missing font file: fall back to Helvetica
            _fonts_ok = False
    return _fonts_ok


_MYANMAR = re.compile(r"[\u1000-\u109F\uA9E0-\uA9FF\uAA60-\uAA7F]+")


def has_myanmar(text: str) -> bool:
    return bool(_MYANMAR.search(text or ""))


# ---- Words printed on the invoice ------------------------------------------------------------
# Burmese invoices are switched off until the wording has been reviewed; with this False every
# invoice prints in English (Burmese names and addresses still print in the Myanmar font).
BURMESE_INVOICES = False

_LABELS = {
    "en": {
        "title": "INVOICE", "no": "Invoice No.", "date": "Invoice Date", "due": "Due Date",
        "order": "Order No.", "po": "Customer PO", "rep": "Sales Rep",
        "bill": "BILL TO", "ship": "DELIVER TO", "same": "Same as billing address",
        "tax_id": "Tax ID", "tel": "Tel", "reg": "Company Reg. No",
        "num": "#", "product": "Product", "batch": "Batch No.", "expiry": "Expiry", "qty": "Qty",
        "price": "Unit Price", "disc": "Disc %", "taxp": "Tax %", "amount": "Amount",
        "subtotal": "Subtotal", "line_disc": "Line discounts", "inv_disc": "Invoice discount",
        "net": "Net amount", "ctax": "Commercial Tax", "total": "TOTAL", "paid": "Amount paid",
        "balance": "BALANCE DUE", "words": "AMOUNT IN WORDS", "terms": "PAYMENT TERMS",
        "terms_text": "Net {days} days. Please pay by <b>{due}</b> quoting invoice number <b>{no}</b>.",
        "bank": "BANK DETAILS", "notes": "NOTES", "sign": "Authorised signature",
        "for": "For {company}", "received": "Goods received in good condition",
        "received2": "Customer name, signature &amp; stamp", "thanks": "Thank you for your business.",
        "page": "Page", "scan": "Scan to pay (MMQR)", "ref": "Reference", "due_amt": "Amount due",
    },
    "my": {
        "title": "ငွေတောင်းခံလွှာ", "no": "ငွေတောင်းခံလွှာအမှတ်", "date": "ရက်စွဲ",
        "due": "ငွေပေးချေရမည့်ရက်", "order": "အော်ဒါအမှတ်", "po": "ဝယ်သူ PO အမှတ်",
        "rep": "အရောင်းတာဝန်ခံ", "bill": "ဝယ်ယူသူ", "ship": "ပို့ဆောင်ရမည့်လိပ်စာ",
        "same": "ဝယ်ယူသူလိပ်စာအတိုင်း", "tax_id": "အခွန်ထမ်းအမှတ်", "tel": "ဖုန်း",
        "reg": "ကုမ္ပဏီမှတ်ပုံတင်အမှတ်",
        "num": "စဉ်", "product": "ပစ္စည်းအမည်", "batch": "Batch အမှတ်", "expiry": "သက်တမ်းကုန်",
        "qty": "အရေအတွက်", "price": "နှုန်း", "disc": "လျှော့ %", "taxp": "အခွန် %",
        "amount": "ကျသင့်ငွေ",
        "subtotal": "စုစုပေါင်း", "line_disc": "လျှော့ဈေး", "inv_disc": "အထူးလျှော့ဈေး",
        "net": "လျှော့ပြီးငွေ", "ctax": "ကုန်သွယ်လုပ်ငန်းခွန်", "total": "ကျသင့်ငွေစုစုပေါင်း",
        "paid": "ပေးချေပြီးငွေ", "balance": "ပေးရန်ကျန်ငွေ", "words": "ငွေပမာဏ (စာဖြင့်)",
        "terms": "ငွေပေးချေမှု စည်းကမ်း",
        "terms_text": "ငွေတောင်းခံလွှာရက်စွဲမှ {days} ရက်အတွင်း။ <b>{due}</b> နောက်ဆုံးထား၍ "
                      "ငွေတောင်းခံလွှာအမှတ် <b>{no}</b> ကို ဖော်ပြပြီး ပေးချေပါရန်။",
        "bank": "ဘဏ်အချက်အလက်", "notes": "မှတ်ချက်", "sign": "တာဝန်ရှိသူ လက်မှတ်",
        "for": "{company} ကိုယ်စား", "received": "ပစ္စည်းများ ကောင်းမွန်စွာ လက်ခံရရှိပါသည်",
        "received2": "လက်ခံသူအမည်၊ လက်မှတ်နှင့် တံဆိပ်",
        "thanks": "ဝယ်ယူအားပေးမှုအတွက် ကျေးဇူးတင်ပါသည်။", "page": "စာမျက်နှာ",
        "scan": "MMQR ဖြင့် စကင်ဖတ်၍ ပေးချေနိုင်ပါသည်", "ref": "ငွေလွှဲအကြောင်းအရာ",
        "due_amt": "ပေးရန်ငွေ",
    },
}


def _styles(burmese: bool) -> dict[str, ParagraphStyle]:
    """Paragraph styles. Latin text stays in Helvetica; Burmese words are switched to the
    Myanmar font inline (see ``_wrap_my``). Burmese stacks above and below the line, so a
    Burmese invoice gets more leading."""
    k = 1.25 if burmese else 1.0
    c = 1.0                    # table cells: mostly product names
    return {
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.5, leading=11 * k,
                               textColor=colors.black),
        "small": ParagraphStyle("small", fontName="Helvetica", fontSize=7.5, leading=9.5 * k,
                                textColor=GREY),
        "label": ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=7.5, leading=10 * k,
                                textColor=BRAND, spaceAfter=1),
        "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10 * c),
        "cell_b": ParagraphStyle("cell_b", fontName="Helvetica-Bold", fontSize=8, leading=10 * c),
        "cell_r": ParagraphStyle("cell_r", fontName="Helvetica", fontSize=8, leading=10 * c,
                                 alignment=TA_RIGHT),
        "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.5, leading=9 * k,
                             textColor=colors.white),
        "th_r": ParagraphStyle("th_r", fontName="Helvetica-Bold", fontSize=7.5, leading=9 * k,
                               textColor=colors.white, alignment=TA_RIGHT),
        "words": ParagraphStyle("words", fontName="Helvetica-Oblique", fontSize=8.5, leading=11 * k),
        "left": ParagraphStyle("left", fontName="Helvetica", fontSize=8.5, leading=11 * k,
                               alignment=TA_LEFT),
    }


def _wrap_my(markup: str, bold: bool = False) -> str:
    """Put Burmese runs of already-safe markup into the Myanmar font."""
    if not _MYANMAR.search(markup or "") or not _myanmar_fonts():
        return markup
    font = MY_BOLD if bold else MY_FONT
    return _MYANMAR.sub(lambda m: f'<font name="{font}">{m.group(0)}</font>', markup)


S = _styles(False)


def _logo_reader(settings: CompanySettings) -> ImageReader | None:
    # Only the billing company's own uploaded logo (Company Settings) is printed;
    # without one the header shows the company name alone.
    return _image(settings.logo_png)


def _fit(text: str, font: str, size: float, width: float) -> str:
    """Shorten ``text`` with an ellipsis so it fits ``width`` points."""
    text = text or ""
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text.rstrip() + "…"


class _InvoiceDoc(BaseDocTemplate):
    def __init__(self, target, invoice: Invoice, settings: CompanySettings, language: str = "en", **kw):
        super().__init__(target, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=MARGIN + HEADER_H, bottomMargin=MARGIN + FOOTER_H,
                         title=f"Invoice {invoice.number}", author=settings.company_name,
                         subject=f"Invoice {invoice.number} - {invoice.bill_to_name}", **kw)
        self.invoice = invoice
        self.settings = settings
        self.burmese = BURMESE_INVOICES and language == "my" and _myanmar_fonts()
        self.L = _LABELS["my" if self.burmese else "en"]
        self.logo = _logo_reader(settings)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=self._decorate)])

    def date(self, d: dt.date | None) -> str:
        """'07 Dec 2026' in English; day-month-year in figures on a Burmese invoice."""
        return (d.strftime("%d-%m-%Y") if d else "") if self.burmese else fmt_date(d)

    def _font(self, text: str, bold: bool = False) -> str:
        """Helvetica for plain English; the Myanmar font for Burmese text."""
        if has_myanmar(text) and _myanmar_fonts():
            return MY_BOLD if bold else MY_FONT
        return "Helvetica-Bold" if bold else "Helvetica"

    def _draw(self, canv, x, y, text, size, bold=False, right=False, width=None):
        font = self._font(text, bold)
        if width:
            text = _fit(text, font, size, width)
        canv.setFont(font, size)
        (canv.drawRightString if right else canv.drawString)(x, y, text)

    # Drawn on every page ------------------------------------------------------
    def _decorate(self, canv, doc):
        inv, st, L = self.invoice, self.settings, self.L
        canv.saveState()
        # top brand bar
        canv.setFillColor(BRAND)
        canv.rect(0, PAGE_H - 6 * mm, PAGE_W, 6 * mm, stroke=0, fill=1)

        top = PAGE_H - MARGIN
        right = PAGE_W - MARGIN

        # Title block on the right. Values are measured first so a long name (e.g. the
        # sales rep) pushes its label left instead of printing over it.
        meta = [(L["no"], inv.number), (L["date"], self.date(inv.issue_date)),
                (L["due"], self.date(inv.due_date)), (L["order"], inv.order.number if inv.order else "")]
        if inv.customer_ref:
            meta.append((L["po"], inv.customer_ref))
        if inv.salesperson is not None:
            meta.append((L["rep"], inv.salesperson.full_name))
        max_val = 58 * mm
        val_w = min(max_val, max(pdfmetrics.stringWidth(v, self._font(v, True), 8.5) for _l, v in meta))
        label_right = right - val_w - 4 * mm
        label_w = max(pdfmetrics.stringWidth(l, self._font(l), 8) for l, _v in meta)
        meta_left = label_right - label_w

        canv.setFillColor(BRAND)
        title_size = 18 if self.burmese else 24
        self._draw(canv, right, top - 8 * mm, L["title"], title_size, bold=True, right=True)
        y = top - 14 * mm
        step = 4.8 * mm if self.burmese else 4.2 * mm
        for label, value in meta:
            canv.setFillColor(GREY)
            self._draw(canv, label_right, y, label, 8, right=True)
            canv.setFillColor(colors.black)
            self._draw(canv, right, y, value, 8.5, bold=True, right=True, width=max_val)
            y -= step

        # Company on the left, kept clear of the title block.
        x = MARGIN
        if self.logo is not None:
            iw, ih = self.logo.getSize()
            h = 30 * mm
            w = min(h * iw / ih, 50 * mm)
            canv.drawImage(self.logo, x, top - h, width=w, height=h, mask="auto",
                           preserveAspectRatio=True, anchor="w")
            x += w + 6 * mm
        room = max(40 * mm, meta_left - 6 * mm - x)
        canv.setFillColor(BRAND_DARK)
        self._draw(canv, x, top - 6 * mm, st.company_name, 15, bold=True, width=room)
        canv.setFillColor(GREY)
        y = top - 11 * mm
        address = (st.address_my or "") if self.burmese else ""
        address = address.strip() or st.address or ""
        details = [l for l in address.splitlines() if l.strip()]
        contact = "  |  ".join(v for v in (st.phone and f"{L['tel']}: {st.phone}", st.email, st.website) if v)
        if contact:
            details.append(contact)
        ids = "  |  ".join(v for v in (st.registration_no and f"{L['reg']}: {st.registration_no}",
                                       st.tax_id and f"{L['tax_id']}: {st.tax_id}") if v)
        if ids:
            details.append(ids)
        line_step = 4.4 * mm if self.burmese else 3.8 * mm
        for line in details[:6]:
            self._draw(canv, x, y, line, 8, width=room)
            y -= line_step

        # separator under header
        canv.setStrokeColor(BRAND)
        canv.setLineWidth(1.2)
        sep_y = PAGE_H - MARGIN - HEADER_H + 4 * mm
        canv.line(MARGIN, sep_y, PAGE_W - MARGIN, sep_y)

        # footer
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.6)
        fy = MARGIN + FOOTER_H - 2 * mm
        canv.line(MARGIN, fy, PAGE_W - MARGIN, fy)
        canv.setFillColor(GREY)
        footer = st.invoice_footer or L["thanks"]
        self._draw(canv, MARGIN, fy - 5 * mm, footer, 7.5, width=PAGE_W - 2 * MARGIN - 50 * mm)
        self._draw(canv, PAGE_W - MARGIN, fy - 5 * mm, f"{inv.number}  |  {L['page']} {doc.page}",
                   7.5, right=True)
        canv.setFillColor(BRAND)
        canv.rect(0, 0, PAGE_W, 3 * mm, stroke=0, fill=1)
        canv.restoreState()


def _party_box(title: str, body: str, width: float, S: dict) -> Table:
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


def _image(data: bytes | None) -> ImageReader | None:
    """A decoded uploaded picture, or None if there is none or it cannot be read."""
    if not data:
        return None
    try:
        reader = ImageReader(io.BytesIO(data))
        reader.getSize()
        reader.getRGBData()             # decode now, so a broken file never stops an invoice
        return reader
    except Exception:  # noqa: BLE001
        return None


def _mmqr_box(invoice: Invoice, settings: CompanySettings, L: dict, S: dict, width: float):
    """The company's MMQR code with what to quote: invoice number and amount due."""
    from reportlab.platypus import Image
    reader = _image(settings.mmqr_png)
    if reader is None or invoice.balance <= 0:
        return None
    iw, ih = reader.getSize()
    side = 23 * mm
    img = Image(io.BytesIO(settings.mmqr_png), width=side, height=side * ih / iw if iw else side)
    dec, cur = settings.currency_decimals, settings.currency_code
    text = [Paragraph(L["scan"], S["label"]),
            Paragraph(f'{L["ref"]}: <b>{_esc(invoice.number)}</b>', S["body"]),
            Paragraph(f'{L["due_amt"]}: <b>{fmt_money(invoice.balance, dec)} {_esc(cur)}</b>', S["body"])]
    t = Table([[img, text]], colWidths=[side + 4 * mm, width - side - 4 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("BOX", (0, 0), (-1, -1), 0.6, RULE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def build_invoice_pdf(invoice: Invoice, settings: CompanySettings, target: str | Path | io.BytesIO,
                      copy_label: str = "", language: str = "en") -> None:
    """Render ``invoice`` to ``target`` (file path or binary stream) in English ('en')
    or Burmese ('my')."""
    dec = settings.currency_decimals
    cur = settings.currency_code
    doc = _InvoiceDoc(str(target) if isinstance(target, Path) else target, invoice, settings, language)
    L = {k: _wrap_my(v) for k, v in doc.L.items()}
    B = {k: _wrap_my(v, bold=True) for k, v in doc.L.items()}      # headings
    S = _styles(doc.burmese)
    W = doc.width
    story = []

    if copy_label:
        # A cancelled invoice is stamped in red so a reprint can never be mistaken for a bill.
        red = copy_label.upper().startswith("CANCELLED")
        story.append(Paragraph(f'<font color="{"#B91C1C" if red else "#5F6B66"}" size="{12 if red else 9}">'
                               f'<b>{_esc(copy_label)}</b></font>', S["body"]))
        story.append(Spacer(0, 2 * mm))

    # Bill to / Ship to ---------------------------------------------------------
    bill = f"<b>{_esc(invoice.bill_to_name)}</b>"
    if invoice.bill_to_address:
        bill += "<br/>" + _lines(invoice.bill_to_address)
    if invoice.bill_to_tax_id:
        bill += f"<br/>{L['tax_id']}: {_esc(invoice.bill_to_tax_id)}"
    cust = invoice.customer
    if cust is not None:
        extra = " | ".join(v for v in (cust.contact_person, cust.phone, cust.email) if v)
        if extra:
            bill += f'<br/><font color="#5F6B66">{_esc(extra)}</font>'
    ship = _lines(invoice.ship_to_address) or L["same"]
    gap = 6 * mm
    half = (W - gap) / 2
    parties = Table([[_party_box(B["bill"], bill, half, S), "", _party_box(B["ship"], ship, half, S)]],
                    colWidths=[half, gap, half])
    parties.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [parties, Spacer(0, 6 * mm)]

    # Line items ------------------------------------------------------------------
    show_disc = any(l.discount_pct for l in invoice.lines)
    head = [B["num"], B["product"], B["batch"], B["expiry"], B["qty"], B["price"]]
    widths = [8 * mm, None, 22 * mm, 18 * mm, (18 if doc.burmese else 16) * mm, 22 * mm]
    if show_disc:
        head.append(B["disc"])
        widths.append(13 * mm)
    head += [B["taxp"], f"{B['amount']} ({cur})"]
    widths += [13 * mm, 26 * mm]
    widths[1] = W - sum(w for w in widths if w)
    right_cols = set(range(4, len(head)))
    data = [[Paragraph(h, S["th_r"] if i in right_cols else S["th"]) for i, h in enumerate(head)]]
    for ln in invoice.lines:
        desc = f"<b>{_esc(ln.description)}</b><br/><font color='#5F6B66' size='7'>{_esc(ln.sku)}</font>"
        row = [Paragraph(str(ln.position), S["cell"]), Paragraph(desc, S["cell"]),
               Paragraph(_esc(ln.batch_no), S["cell"]),
               Paragraph((ln.expiry_date.strftime("%m-%Y") if doc.burmese else ln.expiry_date.strftime("%b %Y"))
                         if ln.expiry_date else "", S["cell"]),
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
    totals = [(L["subtotal"], invoice.subtotal)]
    extra = invoice.extra_discount or Decimal(0)
    line_disc = invoice.discount_total - extra
    reason = f" ({_esc(invoice.discount_reason)})" if invoice.discount_reason else ""
    if line_disc:
        totals.append((L["line_disc"] + (reason if not extra else ""), -line_disc))
    if extra:
        totals.append((L["inv_disc"] + reason, -extra))
    if invoice.discount_total:
        totals.append((L["net"], net))
    # tax breakdown by rate
    by_rate: dict[Decimal, list[Decimal]] = {}
    for ln in invoice.lines:
        b = by_rate.setdefault(Decimal(ln.tax_rate), [Decimal(0), Decimal(0)])
        b[0] += ln.net_amount
        b[1] += ln.tax_amount
    for rate in sorted(by_rate):
        if rate:
            totals.append((f"{L['ctax']} {fmt_rate(rate)}%", by_rate[rate][1]))
    if not any(by_rate) or all(r == 0 for r in by_rate):
        totals.append((L["ctax"], Decimal(0)))
    tot_rows = [[Paragraph(l, S["left"]), Paragraph(fmt_money(v, dec), S["cell_r"])] for l, v in totals]
    tot_rows.append([Paragraph(f"<b>{B['total']} ({cur})</b>", S["left"]),
                     Paragraph(f"<b>{fmt_money(invoice.total, dec)}</b>", S["cell_r"])])
    grand_idx = len(tot_rows) - 1
    if invoice.amount_paid:
        tot_rows.append([Paragraph(L["paid"], S["left"]),
                         Paragraph(fmt_money(-invoice.amount_paid, dec), S["cell_r"])])
        tot_rows.append([Paragraph(f"<b>{B['balance']} ({cur})</b>", S["left"]),
                         Paragraph(f"<b>{fmt_money(invoice.balance, dec)}</b>", S["cell_r"])])
    tw = 80 * mm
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
    words = (amount_in_burmese(invoice.total, cur, dec) if doc.burmese
             else amount_in_words(invoice.total, cur, dec))
    left = [Paragraph(B["words"], S["label"]),
            Paragraph(_esc(words), S["body" if doc.burmese else "words"]),
            Spacer(0, 4 * mm),
            Paragraph(B["terms"], S["label"]),
            Paragraph(L["terms_text"].format(days=terms_days, due=doc.date(invoice.due_date),
                                             no=_esc(invoice.number)), S["body"])]
    if settings.bank_details:
        left += [Spacer(0, 4 * mm), Paragraph(B["bank"], S["label"]),
                 Paragraph(_lines(settings.bank_details), S["body"])]
    if invoice.notes:
        left += [Spacer(0, 4 * mm), Paragraph(B["notes"], S["label"]),
                 Paragraph(_lines(invoice.notes), S["body"])]
    right_col = [tot_tbl]
    qr = _mmqr_box(invoice, settings, {**L, "scan": B["scan"]}, S, tw)       # under the totals: pay what is due
    if qr is not None:
        right_col += [Spacer(0, 4 * mm), qr]
    bottom = Table([[left, "", right_col]], colWidths=[left_w, 8 * mm, tw])
    bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(KeepTogether([bottom]))

    # Signatures ----------------------------------------------------------------------
    sig_w = (W - 20 * mm) / 2
    sig = Table([
        ["", "", ""],
        [Paragraph(f"{L['sign']}<br/><font color='#5F6B66'>"
                   f"{L['for'].format(company=_esc(settings.company_name))}</font>", S["small"]), "",
         Paragraph(f"{L['received']}<br/><font color='#5F6B66'>{L['received2']}</font>", S["small"])],
    ], colWidths=[sig_w, 20 * mm, sig_w], rowHeights=[13 * mm, None])
    sig.setStyle(TableStyle([("LINEBELOW", (0, 0), (0, 0), 0.6, GREY),
                             ("LINEBELOW", (2, 0), (2, 0), 0.6, GREY),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(KeepTogether([Spacer(0, 4 * mm), sig]))
    doc.build(story)


def invoice_pdf_bytes(invoice: Invoice, settings: CompanySettings, copy_label: str = "",
                      language: str = "en") -> bytes:
    buf = io.BytesIO()
    build_invoice_pdf(invoice, settings, buf, copy_label, language)
    return buf.getvalue()
