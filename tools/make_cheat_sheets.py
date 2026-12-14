"""Build one-page cheat sheets per role: docs/Cheat-Sheet-<Role>.pdf.

    python tools/make_cheat_sheets.py [out_dir]

Wording follows the User Guide (tools/make_user_guide.py); change both together.
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guide_pdf import GREEN, GREY, ROOT, TIP_BG

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs")

base = ParagraphStyle("b", fontName="Helvetica", fontSize=9.6, leading=12.6, textColor=colors.black)
H = ParagraphStyle("h", base, fontName="Helvetica-Bold", fontSize=11.5, leading=14.5, textColor=GREEN,
                   spaceBefore=7, spaceAfter=2.5)
LI = ParagraphStyle("li", base, leftIndent=12, firstLineIndent=-12, spaceAfter=2)
TIP = ParagraphStyle("tip", base, fontSize=9.2, leading=12)
GAP = 5 * mm
COLW = (A4[0] - 24 * mm - GAP) / 2


def section(title, items, numbered=True):
    out = [Paragraph(title, H)]
    for i, t in enumerate(items, 1):
        out.append(Paragraph(f"<b>{i}.</b>&nbsp;{t}" if numbered else f"•&nbsp;&nbsp;{t}", LI))
    return KeepTogether(out)


def tip(text):
    t = Table([[Paragraph(text, TIP)]], colWidths=[COLW])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TIP_BG),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return [Spacer(1, 4), t]


def build(role: str, subtitle: str, story: list) -> Path:
    path = OUT / f"Cheat-Sheet-{role}.pdf"

    def decorate(canv, doc):
        canv.saveState()
        canv.setFillColor(GREEN)
        canv.rect(0, A4[1] - 24 * mm, A4[0], 24 * mm, stroke=0, fill=1)
        canv.setFillColor(colors.white)
        canv.setFont("Helvetica-Bold", 19)
        canv.drawString(12 * mm, A4[1] - 13 * mm, f"EOS Inventory · {role} cheat sheet")
        canv.setFont("Helvetica", 9.5)
        canv.drawString(12 * mm, A4[1] - 19.5 * mm, subtitle)
        canv.setFillColor(GREY)
        canv.setFont("Helvetica", 7.5)
        canv.drawString(12 * mm, 7 * mm, "Version 0.2 · Full steps: User Guide (press F1 in the app) · "
                                         "Problems: ask your Admin")
        canv.restoreState()

    doc = BaseDocTemplate(str(path), pagesize=A4, title=f"{role} cheat sheet",
                          author="EOS Distribution")
    top, bottom = 28 * mm, 12 * mm
    h = A4[1] - top - bottom
    frames = [Frame(12 * mm, bottom, COLW, h, id="l", leftPadding=0, rightPadding=0, topPadding=0),
              Frame(12 * mm + COLW + GAP, bottom, COLW, h, id="r", leftPadding=0, rightPadding=0,
                    topPadding=0)]
    doc.addPageTemplates([PageTemplate("p", frames, onPage=decorate)])
    doc.build(story)
    pages = doc.page
    assert pages == 1, f"{path.name} is {pages} pages; shorten it"
    print(f"Wrote {path}")
    return path


SIGN_IN = section("Signing in", [
    "Open <b>EOS Inventory</b>, type your username and password.",
    "First time, or after a reset: choose your own password (8+ characters, letters and numbers).",
    "<b>5 wrong passwords lock the account</b> until an Admin unlocks it.",
    "On a shared PC, <b>Log out</b> when you leave."])
KEYS = section("Handy keys", [
    "<b>F1</b> open the User Guide · <b>F5</b> refresh the screen",
    "<b>Double-click</b> a row to open it · <b>Esc</b> close without saving",
    "<b>Ctrl+M</b> hide or show the menu on the left"], numbered=False)

# -------------------------------------------------------------------------------- Sales
build("Sales", "Orders, quick invoices, payments and your own sales figures", [
    section("New customer order", [
        "<b>Customer Orders</b> → <b>New order</b>.",
        "Choose <b>Department</b>, <b>Customer</b> and <b>Ship from warehouse</b>.",
        "Add products. <b>Available</b> turns red if you order more than can be sold.",
        "Discount if agreed (see right). Delivery instructions go in the <b>Note</b> box.",
        "<b>Save as draft</b>. A Manager approves it, the Warehouse picks and dispatches it."]),
    section("Invoice a dispatched order", [
        "Select the order (status <b>Dispatched</b>) → <b>Create invoice</b>.",
        "Check the <b>Invoice date</b>; add a last-minute <b>Extra discount</b> if agreed.",
        "<b>Create invoice</b>, then <b>Yes</b> to open the PDF to print or send."]),
    section("Quick invoice (counter sale)", [
        "<b>Invoices</b> → <b>New invoice…</b>",
        "Choose <b>Department</b> and <b>Customer</b>; check warehouse and date.",
        "Add products, check the total, <b>Issue invoice</b> → <b>Yes</b>.",
        "Not enough stock on any line? Nothing is created: lower the quantity or change warehouse."]),
    section("Money received", [
        "<b>Invoices</b> → select the invoice → <b>Record payment…</b>",
        "Enter <b>Amount received</b> (part payments are fine), date, <b>Method</b> and "
        "<b>Reference</b> (bank transaction ID or receipt no.).",
        "Record it <b>the same day</b> the money arrives.",
        "Wrong payment? Ask a Manager to void it; never enter a minus amount."]),
    FrameBreak(),
    section("Discounts", [
        "<b>One product</b>: type a % in <b>Disc %</b> on the line.",
        "<b>Free goods</b>: add the bonus as its own line with <b>Disc %</b> 100 (prints as FOC).",
        "<b>Whole order</b>: <b>Extra discount</b> → % or fixed amount, with a <b>Reason</b>.",
        "Above your limit? A Manager must enter the order or invoice."], numbered=False),
    section("Every day", [
        "Start: <b>Invoices</b> → status <i>Overdue</i> → chase your customers.",
        "<b>My sales only</b> is ticked: untick it to see all invoices.",
        "<b>Reports</b> → <i>Sales</i> shows your own figures between two dates."], numbered=False),
    SIGN_IN, KEYS,
    *tip("<b>Invoice status:</b> Unpaid · Partially paid · Overdue (balance due after the due date) · "
         "Paid · Cancelled (entered by mistake; only a Manager can cancel)."),
])

# -------------------------------------------------------------------------------- Warehouse
build("Warehouse", "Receiving, picking, dispatching and looking after stock", [
    section("Receive a delivery", [
        "<b>Purchase Orders</b> → select the order → <b>Receive goods…</b>",
        "Check <b>Receive qty</b> on every line; change it if less arrived.",
        "Type the <b>Batch no.</b> and <b>Expiry date</b> from the box.",
        "Two batches of one product? <b>Split selected line into another batch</b>.",
        "Damaged or doubtful units: enter them under <b>Damaged / on hold</b>.",
        "<b>Receive into stock</b>. Stock can be sold straight away."]),
    section("Pick an approved order", [
        "<b>Customer Orders</b> → select an <b>Approved</b> order → <b>View / pick list</b>.",
        "Take exactly the batches listed (first expiry first). "
        "<b>Export pick list (CSV)</b> to print.",
        "Shelf different? Select the line → <b>Change batches…</b>, type how many from each "
        "batch until they add up, <b>Save</b>.",
        "Read the <b>Note</b> for delivery instructions.",
        "Packed: <b>Mark picked</b>."]),
    section("Dispatch", [
        "When the goods <b>leave the building</b>: select the order → <b>Dispatch</b>.",
        "Stock goes down only now. Sales then creates the invoice."]),
    FrameBreak(),
    section("Stock screen", [
        "<b>Red</b> row: expired, never sold → write off with <b>Adjust…</b>",
        "<b>Amber</b> row: expires soon → tell Sales to sell it first.",
        "<b>Adjust…</b> after a count or for damage; always choose a reason.",
        "<b>Transfer…</b> moves stock to another warehouse.",
        "<b>Hold / release…</b> keeps doubtful units apart; release them if fine.",
        "<b>Movement history</b> shows everything that happened to a batch, and who did it."],
        numbered=False),
    section("Returning goods to a supplier", [
        "Put the bad units <b>on hold</b> first.",
        "<b>Purchase Orders</b> → select the order → <b>Return to supplier…</b>",
        "Enter units per batch, choose the <b>Reason</b>, <b>Return goods</b>. "
        "It shows in <b>Supplier Returns</b> as <i>Awaiting refund</i>."]),
    section("Every day", [
        "Start: pick every <b>Approved</b> order.",
        "During: receive deliveries with batch and expiry; hold doubtful goods.",
        "End: dispatch everything that left; check red and amber rows."], numbered=False),
    SIGN_IN, KEYS,
    *tip("<b>Available</b> = on hand − reserved − on hold. That is what can be sold. "
         "<b>Reserved</b> units belong to approved orders, so don't move them."),
])

# -------------------------------------------------------------------------------- Manager
build("Manager", "Approvals, money, corrections and the EOS Dashboard", [
    section("Approve", [
        "<b>Customer Orders</b> → select a <b>Draft</b> → <b>Approve &amp; reserve stock</b>. "
        "The batches that expire first are reserved.",
        "<b>Purchase Orders</b> → select a Draft PO → <b>Approve</b>. It can then be sent and "
        "received.",
        "Supplier won't send the rest: select the PO → <b>Close short…</b> with a reason."]),
    section("Money owed", [
        "<b>Invoices</b> → status <i>Overdue</i>; untick <b>My sales only</b> to see everyone's.",
        "<b>Reports</b> → <i>Aged receivables</i>: who owes what and how late.",
        "Follow up with the salesperson responsible."], numbered=False),
    section("Correcting mistakes", [
        "<b>Wrong payment</b>: invoice → <b>Payments</b> → select → <b>Void selected payment…</b> "
        "and type why. It stays visible, greyed.",
        "<b>Wrong invoice</b>: void its payments first, then <b>Cancel invoice…</b> with a reason. "
        "Goods go back to the same batches. Then enter the right invoice.",
        "Customer did receive the goods? <b>Don't cancel</b>; talk to the Admin.",
        "<b>Order not needed</b>: <b>Cancel order</b> before dispatch; reserved stock is freed.",
        "Cancelling an invoice <b>cannot be undone</b>."]),
    section("Discounts above the Sales limit", [
        "Enter the order or invoice yourself; you can give any discount.",
        "Always choose or type a <b>Reason</b>; it is printed on the invoice."], numbered=False),
    FrameBreak(),
    section("EOS Dashboard", [
        "Desktop: the <b>EOS Dashboard</b> app. Phone: the web address from your Admin, "
        "<i>Add to Home Screen</i>.",
        "Pick a period (this month, last month, 12 months) and filter by department or "
        "salesperson.",
        "Tap or double-click a salesperson, product or customer for its detail.",
        "<b>Stock</b>: tap a warehouse to see each product and the next expiry.",
        "<b>F5</b> or the refresh button reloads · <b>Alt+Left</b> goes back (desktop).",
        "Sales figures are after discounts; cancelled invoices never count."], numbered=False),
    section("Every day", [
        "Start: approve waiting orders and POs.",
        "During: chase overdue money; fix mistakes with void / cancel.",
        "End: glance at the <b>Audit Log</b> for anything unusual."], numbered=False),
    SIGN_IN, KEYS,
    *tip("You can do everything Sales and Warehouse can, plus approve, void and cancel, and you "
         "see costs, margins and stock value."),
])

# -------------------------------------------------------------------------------- Admin
build("Admin", "Users, settings, data export and keeping the system healthy", [
    section("Staff", [
        "<b>New person</b>: <b>Users &amp; Roles</b> → <b>New user</b>, choose the <b>Role</b> "
        "and give them a temporary password.",
        "<b>Forgotten password</b>: select → <b>Reset password…</b>; they choose a new one "
        "at sign-in.",
        "<b>Locked</b> (5 wrong passwords): ask if it was them, then <b>Unlock</b>.",
        "<b>New job</b>: <b>Edit</b> → change the <b>Role</b>.",
        "<b>Leaves</b>: <b>Edit</b> → untick <b>Account enabled</b> on their last day. Never "
        "reuse a login.",
        "There must always be one active Admin."]),
    section("Roles at a glance", [
        "<b>Sales</b>: customers, orders, invoices, payments, own figures, discounts up to the "
        "limit.",
        "<b>Warehouse</b>: receive, pick, dispatch, adjust, transfer, hold.",
        "<b>Manager</b>: all of that, plus approve, void, cancel, costs and the EOS Dashboard.",
        "<b>Admin</b>: everything, plus users and Company Settings."], numbered=False),
    section("Company Settings", [
        "Company details, currency and invoice wording.",
        "<b>Discount limit</b> for Sales, <b>Expiry warning</b> days and <b>Minimum shelf life to "
        "sell</b>.",
        "<b>Export all data to Excel…</b> (bottom left): all time or a date range, one sheet "
        "per kind of data. Do it monthly as a readable copy."], numbered=False),
    FrameBreak(),
    section("New version of the app", [
        "Read the release notes first.",
        "<i>No database upgrade needed</i>: update PCs one by one over a few days.",
        "<i>Database upgrade needed</i>: update every PC the same day. Sign in, click "
        "<b>Upgrade now (administrator)…</b> and paste the owner connection from the password "
        "manager.",
        "Full steps: Deployment Guide, section 7.1."]),
    section("Keep it safe", [
        "The <b>owner connection</b> (doadmin) lives <b>only in the password manager</b>; never on "
        "a staff PC, by chat or by email.",
        "Staff PCs use the app connection (ecl_app, pool port 25061).",
        "Someone leaves with a work laptop: change the database password (Deployment Guide).",
        "Check the <b>Audit Log</b> weekly: sign-ins, locks, cancellations, voids.",
        "Check the database backups monthly (Deployment Guide checklists)."], numbered=False),
    section("Every day", [
        "Unlock accounts when asked (check it was them).",
        "Add or disable users; keep Company Settings correct."], numbered=False),
    SIGN_IN, KEYS,
    *tip("Phone dashboard: wrong passwords there only pause sign-in for 15 minutes and never "
         "lock the account. Resetting a password signs that person out of every phone."),
])
