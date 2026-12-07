"""Build docs/User-Guide.pdf from the screenshots made by capture_guide_screens.py.

    QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 python tools/capture_guide_screens.py build/guide
    python tools/make_user_guide.py build/guide docs/User-Guide.pdf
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

IMG = Path(sys.argv[1] if len(sys.argv) > 1 else "build/guide")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "docs" / "User-Guide.pdf")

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


def steps(items, bullet=False):
    story.append(ListFlowable(
        [ListItem(Paragraph(t, S["p"]), leftIndent=16) for t in items],
        bulletType="bullet" if bullet else "1", start=None if bullet else 1,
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
    path = IMG / f"{name}.png"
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


# ============================================================================== content
story += [Spacer(1, 45 * mm)]
logo = ROOT / "ecl_inventory" / "assets" / "logo.png"
if logo.exists():
    li = Image(str(logo), width=30 * mm, height=30 * mm * 540 / 305)
    li.hAlign = "CENTER"
    story += [li, Spacer(1, 10 * mm)]
story += [Paragraph("Inventory &amp; Orders", S["title"]), Spacer(1, 4),
          Paragraph("and EOS Dashboard", S["sub"]), Spacer(1, 10 * mm),
          Paragraph("<b>User Guide</b>", ParagraphStyle("ug", S["sub"], fontSize=18, textColor=DARK)),
          Spacer(1, 4),
          Paragraph("Step-by-step instructions for every screen, and first-time setup", S["sub"]),
          Spacer(1, 40 * mm),
          Paragraph(f"For EOS Distribution · departments Ri and Co and Eucalyptus<br/>"
                    f"App version {APP_VERSION} · {dt.date.today():%B %Y}", S["sub"])]

story.append(PageBreak())
story.append(Paragraph("Contents", S["part"]))
toc = TableOfContents()
toc.levelStyles = [S["toc1"], S["toc2"]]
toc.dotsMinLevel = 1
story.append(toc)

# ---------------------------------------------------------------------------------- Part 1
part("Part 1 · Getting started")

h1("1.1 What the system does")
p("Everyone in the company works in one shared, live database. When a salesperson in Pathein "
  "issues an invoice, the stock in that warehouse goes down straight away and managers in "
  "North Dagon see it on their dashboard.")
table([
    ["Area", "What it covers"],
    ["Stock", "Every product is tracked by batch number and expiry date, in five warehouses "
              "(North Dagon Main, North Dagon Minor 1 and 2, Pathein, Mandalay)."],
    ["Selling", "Customer orders (approve, pick, dispatch, invoice) or a quick New invoice form. "
                "Stock is always taken from the batch that expires first."],
    ["Invoices", "Professional PDF invoices issued by EOS Distribution, with discounts and "
                 "payment tracking."],
    ["Departments", "Every sale belongs to Ri and Co or Eucalyptus, for reporting."],
    ["Buying", "Purchase orders to suppliers, and receiving goods into stock."],
    ["EOS Dashboard", "A separate app for Managers and Admins: charts for meetings, and details "
                      "per salesperson, product, customer, department and warehouse."],
], [35, 135])

h1("1.2 Who can do what")
p("Each person has their own login and one <b>role</b>. The role decides which screens they see. "
  "If a button is missing for you, your role does not allow that action.")
table([
    ["Task", "Admin", "Manager", "Sales", "Warehouse"],
    ["Users, company settings", "Yes", "", "", ""],
    ["Products, warehouses, departments, suppliers", "Yes", "Yes", "View", "View"],
    ["Customers", "Yes", "Yes", "Yes", ""],
    ["Create customer orders and invoices", "Yes", "Yes", "Yes", ""],
    ["Give discounts", "Any", "Any", "Up to the limit", ""],
    ["Approve orders and purchase orders", "Yes", "Yes", "", ""],
    ["Pick, dispatch, receive goods, adjust and move stock", "Yes", "Yes", "", "Yes"],
    ["Record payments", "Yes", "Yes", "Yes", ""],
    ["Sales figures", "All", "All", "Own only", ""],
    ["Costs, margins and stock value", "Yes", "Yes", "", ""],
    ["EOS Dashboard app", "Yes", "Yes", "", ""],
], [78, 22, 22, 24, 24])

h1("1.3 Install the app")
h2("Windows")
steps(["Run <b>EucalyptusInventory-Setup.exe</b> and click <b>Next</b> until it finishes. "
       "(Or unzip the portable version and open <b>EucalyptusInventory.exe</b>.)",
       "The Start menu now has <b>Eucalyptus Inventory</b> (the main app) and, for managers, "
       "<b>EOS Dashboard</b>.",
       "If Windows shows \"Windows protected your PC\", click <b>More info</b> → <b>Run anyway</b>."])
h2("Mac")
steps(["Unzip <b>EucalyptusInventory-mac.zip</b> and drag both apps into <b>Applications</b>.",
       "The first time only: right-click (or Control-click) the app, choose <b>Open</b>, then "
       "<b>Open</b> again. After that it opens normally."])

h1("1.4 Connect to the live database")
p("Do this once on each computer. Your administrator gives you the server details.")
steps(["Open the app. On the sign-in screen click <b>Database connection settings…</b>.",
       "Choose <b>Shared PostgreSQL server (recommended)</b> and fill in <b>Server host</b>, <b>Port</b>, "
       "<b>Database</b> (<i>ecl_inventory</i>), <b>DB user</b> (<i>ecl_app</i>) and <b>DB password</b>.",
       "Set <b>SSL mode</b> to <b>require</b>.",
       "Click <b>Test connection</b>. When it says the connection works, click <b>Save</b>."])
img("connection", 110)
note("The database password is not your personal password. Never write it on paper near the "
     "computer or share it outside the company.")

h1("1.5 Sign in")
steps(["Type your <b>Username</b> and <b>Password</b> and click <b>Sign in</b>.",
       "The first time, you are asked to choose a new password (at least 8 characters, letters "
       "and numbers).",
       "To change it later, click <b>your name</b> at the top right and choose <b>Change password…</b>.",
       "When you finish, click your name and choose <b>Log out</b>, especially on a shared computer."])
img("signin", 75)

h1("1.6 Finding your way around")
img("main", 170, "The main window: menu on the left, the chosen screen on the right.")
img("sidebar_folded", 40, "Records and Administration folded away.")
steps(["The <b>menu on the left</b> lists the screens your role can use, grouped into Sales, Stock, "
       "Records, Reports and Administration.",
       "Click a group heading (for example <b>RECORDS</b>) to fold its screens away; click it again "
       "to open it. The small arrow shows whether the group is open.",
       "Click the <b>menu button</b> (three lines, top left) or press <b>Ctrl+M</b> to hide the whole "
       "menu and give the screen more room. Click it again to bring the menu back. The app "
       "remembers your choice.",
       "At the top right: <b>Help</b> opens this guide (or press <b>F1</b>), <b>Refresh</b> reloads the "
       "screen, and <b>your name</b> has Change password and Log out.",
       "Every list has a <b>search box</b>. Use the <b>Sort</b> box (for example <i>Newest first</i>, "
       "<i>Customer A-Z</i>, <i>Largest balance</i>) or click a column heading to sort; click the "
       "heading again to reverse. Each list remembers your choice.",
       "Long lists (orders, invoices, purchase orders) show the newest 1,000. A note under the list "
       "says so; use search or the filters to find older ones.",
       "Double-click a row to open it.",
       "Lists refresh by themselves every minute. Press <b>F5</b> (or click <b>Refresh</b>) "
       "to see other people's changes immediately.",
       "<b>Export CSV</b> saves the list for Excel."], bullet=True)
tip("An amber strip saying <b>Trial database</b> means you are in the sample-data copy for trying out "
    "the software. Nothing you do there affects real records.")

# ---------------------------------------------------------------------------------- Part 2
part("Part 2 · First-time setup (Administrator)")
p("Do these steps once, in this order, before staff start using the system. Each step needs "
  "the one before it: for example, products need suppliers and departments, and opening stock "
  "needs products and warehouses.")
table([
    ["Step", "Screen", "What you need to have ready"],
    ["1", "Create the database", "From your IT person or cloud provider (see 2.1)."],
    ["2", "Company Settings", "EOS Distribution address, phone, email, company registration no., "
                              "taxpayer ID (TIN), bank details, logo file (PNG or JPG)."],
    ["3", "Warehouses", "Address of each of the five warehouses."],
    ["4", "Departments", "Already created: Ri and Co, Eucalyptus. Check the names."],
    ["5", "Users & Roles", "Name, username and role for every staff member."],
    ["6", "Suppliers", "Name, contact person, phone, email, address."],
    ["7", "Products", "Code, name, strength, form, pack size, selling price, cost, tax %, "
                      "reorder level, storage conditions."],
    ["8", "Customers", "Name, type, contact, phone, billing and delivery address, payment terms, "
                       "tax ID, credit limit."],
    ["9", "Opening stock", "A stock count of every warehouse: product, batch number, expiry date "
                           "and quantity of each batch on the shelf."],
    ["10", "Check", "Look at the Stock screen and the EOS Dashboard."],
], [12, 38, 120])
tip("Prepare the product and customer lists in Excel first. Typing them in is then quick, and the "
    "same list is useful for checking afterwards.")

h1("2.1 Create the database")
p("For the live system your IT person or the administrator creates a cloud database and runs the "
  "one-time setup command. The full technical steps are in <b>LIVE_DATABASE_SETUP.md</b>. The setup "
  "creates the first <b>admin</b> login, the two departments and the five warehouses for you.")
p("To try the system on one computer first, simply open the app without connecting to a server. "
  "The <b>First-time setup</b> window appears:")
steps(["Enter a <b>Username</b> (e.g. <i>admin</i>), your <b>Full name</b> and a password twice.",
       "To try the software with sample records, tick <b>Fill with sample data</b> (the password "
       "boxes fill in with <i>test1234</i>). Leave it unticked for a real, empty database.",
       "Click <b>Create database &amp; admin</b>, then sign in."])
img("firstrun", 100)

h1("2.2 Company Settings")
p("These details are printed on every invoice. Placeholders are shown in [square brackets]: "
  "replace all of them.")
steps(["Click <b>Company Settings</b> in the menu.",
       "Fill in <b>Company name</b> (EOS Distribution), <b>Phone</b>, <b>Email</b>, <b>Website</b>, "
       "<b>Company registration no.</b>, <b>Taxpayer ID (TIN)</b> and <b>Address</b>.",
       "In <b>Bank details</b> type the bank name, account name, account number and branch, one per line.",
       "Check <b>Invoice footer text</b>.",
       "On the right: <b>Default payment terms (days)</b> (e.g. 30), <b>Expiry warning (days)</b> "
       "(stock expiring within this many days is shown in amber), <b>Minimum shelf life to sell "
       "(days)</b> (batches closer to expiry than this are never given to customers) and "
       "<b>Default tax rate for new products</b>.",
       "<b>Most discount Sales staff can give (%)</b>: the largest total discount (line and extra "
       "discounts together) a salesperson can put on one order or invoice. Managers and Admins "
       "have no limit. 100 means no limit.",
       "Click <b>Upload logo…</b> and choose the EOS Distribution logo file.",
       "<b>Address in Burmese</b>: the address printed on invoices printed in Burmese. The company "
       "name always prints in English. Leave it empty to print the English address.",
       "<b>MMQR payment code</b> (scroll down): click <b>Upload…</b> and choose the company's MMQR "
       "picture (PNG or JPG, as given by the bank). It is printed on every invoice that still has "
       "money to pay, with <i>Scan to pay (MMQR)</i>, the invoice number to quote and the amount due.",
       "Click <b>Save settings</b>."])
img("settings", 170)

h1("2.3 Warehouses")
p("The five warehouses already exist. Add their real addresses:")
steps(["Click <b>Warehouses</b>. Double-click a warehouse (or select it and click <b>Edit</b>).",
       "Type the <b>Address</b> and click <b>Save</b>.",
       "Only one warehouse can be <b>Official warehouse</b> (North Dagon Main). It is the default "
       "for new orders. Ticking it on another warehouse moves the flag there.",
       "To add a new warehouse, click <b>New warehouse</b>, enter a short <b>Code</b> "
       "(e.g. <i>YGN2</i>), <b>Name</b> and <b>Address</b>, and click <b>Save</b>.",
       "A warehouse you no longer use: untick <b>Active</b>. Its history is kept."])
img("warehouses", 170)

h1("2.4 Departments")
steps(["Click <b>Departments</b>. Check that <b>Ri and Co</b> and <b>Eucalyptus</b> are listed.",
       "To rename one, double-click it, change <b>Name</b>, and click <b>Save</b>.",
       "Departments are used for reports and dashboards only. Invoices always show EOS Distribution."])

h1("2.5 Users & Roles")
steps(["Click <b>Users &amp; Roles</b>, then <b>New user</b>.",
       "Enter a <b>Username</b> (short, no spaces, e.g. <i>aung.k</i>), <b>Full name</b> (this name "
       "appears on invoices as Sales Rep and on the dashboard) and <b>Email</b>.",
       "Choose the <b>Role</b>: Admin, Manager, Sales or Warehouse (see 1.2).",
       "For Sales staff choose their <b>Department</b> (Ri and Co or Eucalyptus). A salesperson "
       "always sells for their own department, and sees the orders and invoices of their whole "
       "department, not the other department's.",
       "Type a <b>Temporary password</b> and give it to the person privately. They must change it "
       "when they first sign in.",
       "Click <b>Save</b>. Repeat for every staff member."])
img("user_form", 105)
tip("Give every person their own login. Sales are credited to the person who is signed in, so "
    "shared logins make the sales figures wrong.")
note("After 5 wrong passwords in a row an account is locked for 15 minutes. An Admin can unlock "
     "it at once with <b>Reset password</b>. The list shows <i>(locked)</i> next to a locked user.")

h1("2.6 Suppliers")
steps(["Click <b>Suppliers</b>, then <b>New supplier</b>.",
       "Enter a <b>Supplier code</b> (e.g. <i>SUP01</i>), <b>Name</b>, <b>Contact person</b>, "
       "<b>Phone</b>, <b>Email</b> and <b>Address</b>.",
       "Click <b>Save</b>."])

h1("2.7 Products")
steps(["Click <b>Products</b>, then <b>New product</b>.",
       "<b>SKU / Code</b>: your own short code, e.g. <i>PCM500</i>. It must be unique.",
       "<b>Brand / product name</b> and <b>Generic name (INN)</b>, e.g. Paracetamol.",
       "<b>Strength</b> (500 mg), <b>Dosage form</b> (Tablet), <b>Pack size</b> (10 x 10 tablets) "
       "and <b>Selling unit</b> (Box). Quantities everywhere are counted in the selling unit.",
       "<b>Category</b>, <b>Manufacturer</b> and <b>Storage conditions</b> (e.g. Store below 30°C).",
       "<b>Selling price</b> per selling unit, <b>Standard cost</b> (what you pay; used for margins "
       "and stock value) and <b>Commercial tax %</b>.",
       "<b>Reorder level</b>: when available stock falls to this number, the product appears in "
       "the low-stock report.",
       "Click <b>Save</b>."])
img("product_form", 160)

h1("2.8 Customers")
steps(["Click <b>Customers</b>, then <b>New customer</b>.",
       "Enter <b>Customer code</b>, <b>Name</b> and <b>Type</b> (Pharmacy, Clinic, Hospital…).",
       "Enter <b>Contact person</b>, <b>Phone</b>, <b>Email</b> and <b>Tax ID</b>.",
       "<b>Billing address</b> is printed on invoices. Fill <b>Delivery address</b> only if goods "
       "go somewhere else.",
       "<b>Payment terms (days)</b>: how long they have to pay. <b>Credit limit</b> is optional.",
       "<b>Invoice language</b>: English or Burmese. Their invoices print in this language unless "
       "you choose otherwise when printing.",
       "Click <b>Save</b>."])
img("customer_form", 160)

h1("2.9 Opening stock")
p("Enter the stock that is already on your shelves, one batch at a time. Do a stock count of "
  "each warehouse first.")
steps(["Click <b>Stock</b>, then <b>Opening stock…</b>.",
       "Choose the <b>Product</b> (type part of the name to search) and the <b>Warehouse</b>.",
       "Copy the <b>Batch / lot no.</b> and <b>Expiry date</b> exactly as printed on the box.",
       "Enter the <b>Quantity</b> in selling units (e.g. boxes).",
       "<b>Unit cost</b>: leave it to use the product's standard cost, or enter the actual cost of "
       "that batch.",
       "Click <b>Save &amp; add another</b> and continue with the next batch. Click <b>Save</b> for "
       "the last one."])
img("opening_stock", 115)
note("Expired stock cannot be entered as opening stock. Keep it out of the count and dispose of "
     "it according to your procedure.")

h1("2.10 Check everything")
steps(["Open <b>Stock</b>: every batch should be listed with the right warehouse and quantity.",
       "Open <b>Reports → Stock summary</b> to compare totals with your count sheet.",
       "Open the <b>EOS Dashboard</b> app, <b>Warehouses</b> tab: all five warehouses should be "
       "listed with their stock.",
       "Sign in once as a Sales user and once as a Warehouse user to check what they see."])

# ---------------------------------------------------------------------------------- Part 3
part("Part 3 · Everyday tasks")

h1("3.1 Buying stock: purchase orders")
steps(["Click <b>Purchase Orders</b>, then <b>New PO</b>.",
       "Choose the <b>Supplier</b> and <b>Deliver to warehouse</b>. Optionally enter "
       "<b>Expected delivery</b> and the <b>Supplier reference</b>.",
       "Click <b>+ Add line</b> for each product, and enter <b>Quantity</b> and <b>Unit cost</b>.",
       "Click <b>Save</b>. The PO is a <b>Draft</b>.",
       "A manager selects it and clicks <b>Approve</b>. It can now be sent to the supplier."])
img("po_form", 150)

h1("3.2 Receiving goods")
p("When the delivery arrives (Warehouse staff or Manager):")
steps(["In <b>Purchase Orders</b>, select the order and click <b>Receive goods…</b>.",
       "For each line, check the <b>Receive qty</b>. Change it if less arrived.",
       "Type the <b>Batch no.</b> and <b>Expiry date</b> from the packaging.",
       "If one product arrived in two batches, select the line and click <b>Split selected line "
       "into another batch</b>, then share the quantity between the two lines.",
       "Click <b>Receive into stock</b>. The stock is available to sell immediately.",
       "If part of the order is still to come, the PO shows <b>Partially received</b>; receive the "
       "rest later the same way.",
       "Damaged or doubtful goods: enter how many in <b>Damaged / on hold</b>. They are counted in "
       "stock but kept apart: never sold, reserved or transferred, until you return them to the "
       "supplier (3.9) or release them (3.7)."])
img("receive", 165)
h2("The supplier will not send the rest")
steps(["Select the partly received PO and click <b>Close short…</b> (Managers).",
       "Type the reason, for example <i>supplier out of stock</i>. The PO shows <b>Closed short</b> "
       "and nothing more can be received on it."])

h1("3.3 Customer orders")
p("Use customer orders when goods need approval and picking before they leave the warehouse.")
h2("Step 1: create the order (Sales)")
steps(["Click <b>Customer Orders</b>, then <b>New order</b>.",
       "Choose the <b>Department</b>, <b>Customer</b> and <b>Ship from warehouse</b>.",
       "<b>Salesperson</b> is you. Managers can choose another salesperson.",
       "Add the products. <b>Available</b> shows sellable stock; it turns red if you order more.",
       "If agreed with the customer, add a discount (see 3.5 Discounts).",
       "Write anything the team should know in the <b>Note</b> box on the right (delivery "
       "instructions, who to call, agreed terms).",
       "<b>Attachments</b>: click <b>Attach file…</b> to keep the customer's own order, a "
       "prescription, a photo or a spreadsheet with the order. PDF, pictures, Word and Excel, up to "
       "10 MB each. The files are kept in the database, so everyone sees them on any computer.",
       "Click <b>Save as draft</b>."])
img("order_form", 165)
h2("Step 2: approve (Manager)")
steps(["Select the order and click <b>Approve &amp; reserve stock</b>. The batches that expire first "
       "are reserved for this customer."])
h2("Step 3: pick and dispatch (Warehouse)")
steps(["Select the order and click <b>View / pick list</b>. It shows exactly which batch to take "
       "from the shelf. Click <b>Export pick list (CSV)</b> to print it.",
       "When the goods are packed, click <b>Mark picked</b>.",
       "When they leave the warehouse, click <b>Dispatch</b>. Stock is now deducted."])
img("picklist", 165)
tip("The order window also shows the <b>Note</b> and the <b>Attachments</b>. Double-click a file "
    "(or select it and click <b>Open</b>) to open it. Files can be added at any stage, for example "
    "the signed delivery note after dispatch. Only the person who added a file, or a manager, can "
    "remove it.")
h2("Step 4: invoice (Sales or Manager)")
steps(["Select the dispatched order and click <b>Create invoice</b>.",
       "Check the <b>Invoice date</b>. If a discount was agreed when invoicing (for example for "
       "prompt payment), enter it under <b>Extra discount</b>. The total updates as you type.",
       "Click <b>Create invoice</b>, then <b>Yes</b> to open the PDF to print or send."])
img("create_invoice", 120)
h2("See the invoice of an order")
steps(["The <b>Invoice</b> column shows the invoice number of every invoiced order.",
       "Select an invoiced order and click <b>View invoice</b>: the invoice opens on screen with its "
       "lines, discounts, total and balance due. From there you can open or save the PDF or "
       "record a payment."])
img("order_invoice", 150)
tip("Finished orders stay in the list as history with the status <b>Invoiced</b>. The <b>Paid</b> "
    "column shows whether the invoice is <b>Paid</b>, <b>Part paid</b>, <b>Unpaid</b> or "
    "<b>Overdue</b> (— means not invoiced yet). Choose <i>Sort: Payment</i> to see overdue orders first. "
    "<b>Files</b> shows how many attachments an order has.")
tip("An order can be cancelled with <b>Cancel order</b> before it is dispatched. Any reserved stock "
    "is released.")

h1("3.4 New invoice (quick)")
p("For a sale that does not need approval and picking, such as a counter sale. Stock is taken "
  "and the invoice issued in one step.")
steps(["Click <b>Invoices</b>, then <b>New invoice…</b>.",
       "Choose the <b>Department</b> (Ri and Co or Eucalyptus) and the <b>Customer</b>.",
       "<b>Bill to name</b> and <b>Bill to address</b> fill in automatically; change them for this "
       "invoice if needed.",
       "Check <b>Ship from warehouse</b>, <b>Salesperson</b> and <b>Invoice date</b>.",
       "Add the products and quantities. Check the total at the bottom right.",
       "If agreed, add a discount (see 3.5 Discounts).",
       "Click <b>Issue invoice</b>, then <b>Yes</b> to confirm.",
       "Click <b>Yes</b> to open the PDF."])
img("new_invoice", 165)
note("If there is not enough stock for any line, the invoice is not created and nothing changes. "
     "Reduce the quantity or choose another warehouse.")

h1("3.5 Discounts")
p("Discounts can be given in three ways, alone or together. Every discount is shown on the invoice, "
  "and sales figures and the EOS Dashboard always count sales after discounts.")
table([
    ["Discount", "How", "Example"],
    ["On one product", "Type a percentage in <b>Disc %</b> on that line.",
     "5% off Paracetamol for a large quantity."],
    ["Free goods (bonus)", "Add the bonus quantity as its own line with <b>Disc %</b> 100. It is "
     "printed as <b>FOC</b> (free of charge) and the stock is still deducted.",
     "Buy 10 boxes, get 1 free."],
    ["On the whole order or invoice", "Under <b>Extra discount</b> choose <b>Percentage off the "
     "total</b> or <b>Fixed amount off</b>, enter the value and choose or type a <b>Reason</b>.",
     "2% for paying in cash; 5,000 MMK to round off the total."],
], [38, 82, 50])
steps(["The reason (prompt payment, bulk order, promotion, hospital contract, short-expiry stock, "
       "loyal customer, goodwill, rounding off, or your own words) is printed on the invoice next "
       "to the discount.",
       "The whole-order discount is shared across the lines in proportion to their value, so tax "
       "is still worked out correctly on each line.",
       "A discount can also be agreed at the last moment, when a dispatched order is invoiced.",
       "Sales staff can give discounts up to the limit set in <b>Company Settings</b>. For more, "
       "ask a manager to enter the order or invoice."], bullet=True)

h1("3.6 Invoices and payments")
steps(["Click <b>Invoices</b>. Use the status box to show Unpaid, Partially paid, Overdue or Paid.",
       "<b>My sales only</b> (ticked for Sales staff) shows your own invoices. Untick it to see all.",
       "To look at an invoice on screen, select it and click <b>View</b>.",
       "To print an invoice again, select it and click <b>Open PDF</b> or <b>Save PDF…</b>.",
       "<b>Print in</b>: the invoice prints in the customer's language (set on the customer). "
       "Choose <i>English</i> or <i>Burmese</i> to print this copy in the other language. Burmese "
       "invoices have Burmese headings, terms and amount in words; product names stay as entered.",
       "When money arrives, select the invoice and click <b>Record payment…</b>.",
       "Enter the <b>Amount received</b> (part payments are fine), <b>Payment date</b>, <b>Method</b> "
       "and <b>Reference</b> (bank transaction ID or receipt number). Click <b>Save</b>.",
       "Click <b>Payments</b> to see all payments on an invoice.",
       "A payment entered by mistake: in <b>Payments</b>, select it and click <b>Void selected "
       "payment…</b> (Managers), and type why. It stays in the list, greyed and marked VOIDED with "
       "who voided it and why, but no longer counts as paid."])
img("payment", 95)
img("invoice_view", 160, "An invoice on screen, with the Print in choice next to Open PDF.")

h1("3.7 Stock")
steps(["Click <b>Stock</b> to see every batch in every warehouse. Filter by warehouse or expiry.",
       "Rows in <b>red</b> have expired; <b>amber</b> rows expire soon.",
       "<b>Adjust…</b>: correct the quantity after a stock count, or write off damaged or expired "
       "stock. Choose a reason; every adjustment is recorded.",
       "<b>Transfer…</b>: move stock to another warehouse (e.g. North Dagon Main to Pathein). "
       "Choose the destination and quantity.",
       "<b>Hold / release…</b>: keep units apart, for example damaged boxes waiting for the "
       "supplier. Held units show under <b>On hold</b> and are never sold or moved. Release them "
       "when they turn out to be fine. <b>Available</b> is on hand minus reserved minus on hold.",
       "<b>Movement history</b>: everything that happened to the selected batch, and who did it."])
img("stock", 170)
img("hold", 110)

h1("3.8 Reports")
table([
    ["Report", "Use it to"],
    ["Stock summary", "See how much of each product is in each warehouse, and its value."],
    ["Expiry report", "List batches expiring within a chosen number of days, to sell or return first."],
    ["Aged receivables", "See who owes money and how late it is (Managers)."],
    ["Sales", "Sales between two dates by product, customer, salesperson or department. "
              "Sales staff see their own."],
], [40, 130])
steps(["Choose the dates or options and click <b>Run</b>.",
       "Click <b>Export CSV</b> to open the report in Excel."])
img("reports", 170)

h1("3.9 Returning goods to a supplier")
p("When a supplier sends damaged, wrong or short-dated goods and agrees to a refund, a credit "
  "or a replacement.")
steps(["Receive the goods as usual and put the bad units <b>on hold</b> (3.2). They stay out of "
       "sale while you talk to the supplier.",
       "In <b>Purchase Orders</b>, select the order and click <b>Return to supplier…</b>.",
       "Enter how many units go back for each batch (units on hold are taken first), choose the "
       "<b>Reason</b> and add notes. Click <b>Return goods</b>. The units leave stock and a return "
       "(SR-…) is created with the status <b>Awaiting refund</b>.",
       "When the supplier settles, open <b>Supplier Returns</b>, select the return and choose:",
       ], )
table([
    ["Supplier…", "Click", "Result"],
    ["pays money back", "<b>Record refund / credit…</b>, choose <i>Refunded</i>, enter the amount, "
     "date, method and reference", "Status <b>Refunded</b>"],
    ["gives credit for a later order", "<b>Record refund / credit…</b>, choose <i>Credit</i>; "
     "later <b>Credit used…</b> and enter the PO number", "<b>Credit from supplier</b>, then "
     "<b>Credit used</b>"],
    ["sends new goods", "<b>Receive replacement…</b>, enter batch, expiry and quantity",
     "Stock goes back up; status <b>Replaced</b>"],
], [38, 82, 50])
img("return_form", 150)
img("supplier_returns", 170)
steps(["Click <b>By supplier</b> to see, for each supplier, how much was returned, refunded, still "
       "awaited and unused credit. Useful when choosing suppliers."], bullet=True)
img("return_summary", 150)
note("Warehouse staff can put stock on hold; creating returns and recording refunds is for "
     "Managers and Admins. Every step is in the Audit Log.")

# ---------------------------------------------------------------------------------- Part 4
part("Part 4 · EOS Dashboard (Managers and Admins)")

h1("4.1 Open the EOS Dashboard")
p("EOS Dashboard is a separate app for meetings and for looking into the figures. It reads the "
  "same live database as the main app but cannot change anything, so it is safe on a "
  "meeting-room screen. The main app has no charts; everything is here.")
steps(["Open <b>EOS Dashboard</b> from the Start menu (or Applications on a Mac).",
       "Sign in with your usual username and password. Sales and Warehouse logins are not accepted.",
       "Figures refresh every 5 minutes. Press <b>F5</b> (or click <b>Refresh</b>) for the latest.",
       "When you finish, click your name at the top right and choose <b>Sign out</b>."])

h1("4.2 Choose what to look at")
p("The bar under the title applies to every tab.")
steps(["<b>Period</b>: this month, last month, this or last quarter, this year, last 12 months, or "
       "<b>Custom dates…</b> to type your own <b>from</b> and <b>to</b> dates.",
       "<b>Department</b>: all, Ri and Co, or Eucalyptus.",
       "<b>Salesperson</b>: everyone, or one person.",
       "Each figure is compared with the period just before it (for example last month with the "
       "month before)."])

h1("4.3 Overview")
img("dash_app", 170, "Overview: figures at the top, sales by month, the leaders, and what needs attention.")
steps(["<b>Top strip:</b> net sales, gross margin, invoices, money owed and stock value for the "
       "period. The green or red arrow compares with the same days of the previous period. The small "
       "bars show the last months.",
       "<b>Click Net sales, Gross margin or Invoices</b> in the strip to show it by month in the big "
       "chart. Click <b>Outstanding</b> to see who owes money, or <b>Stock at cost</b> for the "
       "warehouses.",
       "<b>Net sales by month</b> has one bar per calendar month (1st to month end). The current month "
       "is drawn dashed because it is not finished. <b>By department</b> splits each bar by department.",
       "<b>Month to date</b> is the running total of this month (green) against last month "
       "(grey dashed), day by day.",
       "<b>Salespeople</b>, <b>Products</b> and <b>Customers</b> list the leaders with their sales and "
       "the change against the previous period. \u201cwas 389k\u201d means no sales this period but "
       "389k before. <b>Table</b> lists everyone and exports to CSV.",
       "<b>Money owed</b> splits unpaid balances by how late they are; the warm colours are overdue. "
       "<b>Expiring</b> lists the batches that expire soonest. <b>To do</b> counts the work waiting. "
       "<b>Stock by warehouse</b> shows each warehouse, with \u26a0 for batches expiring soon.",
       "Point at any bar, line or row to see the exact amounts. <b>Click it to open the details:</b> a "
       "salesperson, product, customer, department or warehouse."])

h1("4.4 Details per salesperson, product, customer and department")
p("The <b>Salespeople</b>, <b>Products</b>, <b>Customers</b> and <b>Departments</b> tabs all work "
  "the same way, and look like the Overview: a row of key figures (short amounts such as 22.72M; "
  "point at one for the exact figure), net sales by month, and ranked lists with the change "
  "against the previous period.")
img("dash_people", 170, "Salespeople tab: the list on the left, the chosen person on the right.")
steps(["The list on the left shows each one with net sales, change against the previous period, "
       "share of the total, invoices, margin and money owed. Use the <b>Sort</b> box (Highest sales, "
       "Biggest growth, Name, Most owed, Most overdue) or click a column heading.",
       "Type in the search box to find one quickly.",
       "Click a row. The right side shows that one's figures, sales by month for the last 12 months, "
       "and its top products, customers, salespeople or departments, and money owed by age.",
       "<b>Keep clicking to follow the thread:</b> click a row in a ranked list (for example a "
       "customer in a salesperson's top customers) to open that customer. <b>Table</b> shows the "
       "numbers behind a panel, with CSV export.",
       "At the bottom is every invoice in the period. Double-click one to see its lines.",
       "Click <b>Back</b> at the top left (or press <b>Alt+Left</b>) to return to where you were."])
img("dash_product", 170, "A product: sales by month, who buys and sells it, stock by batch and expiry.")
tip("A product also shows its <b>stock on hand</b> in every warehouse, by batch and expiry date. "
    "Amber rows expire soon; red rows have expired.")

h1("4.5 Warehouses")
steps(["Click the <b>Warehouses</b> tab. The list shows units, value at cost, and batches expiring "
       "soon or expired in each warehouse.",
       "Click a warehouse to see its products (largest value first) and all its batches by expiry date.",
       "Click a product bar, or double-click a product, to open that product's sales and stock."])
img("dash_warehouse", 170)

h1("4.6 Using it in a meeting")
steps(["Click <b>Presentation mode</b>: the dashboard fills the screen with larger figures. "
       "Press <b>Esc</b> to go back.",
       "Click <b>Export PDF</b> to save what is on screen as a handout. On a detail tab this is the "
       "chosen salesperson, product, customer, department or warehouse.",
       "Every table has <b>Export CSV</b> to open it in Excel."])

# ---------------------------------------------------------------------------------- Part 5
part("Part 5 · Administration")

h1("5.1 Staff joining, leaving and forgotten passwords")
steps(["<b>Forgotten password:</b> in <b>Users &amp; Roles</b>, select the person, click "
       "<b>Reset password…</b> and give them the temporary password. They choose a new one at sign-in.",
       "<b>Change of job:</b> select the person, click <b>Edit</b> and change the <b>Role</b>.",
       "<b>Someone leaves:</b> click <b>Edit</b> and untick <b>Account enabled</b>. Their past sales "
       "stay in the reports. Do not reuse their login for someone else."])
note("There must always be at least one active Admin. The system will not let you disable the last one.")

h1("5.2 Audit log")
steps(["Click <b>Audit Log</b> (Managers and Admins).",
       "It lists every change: who, when and what. Search for an invoice number, product or name.",
       "It cannot be edited or deleted by anyone using the app."])

h1("5.3 Trial database (sample data)")
p("Use a separate trial database to try out the software. Everything in it is made-up sample data "
  "(example hospitals, pharmacies and suppliers) and every screen shows the amber "
  "<b>Trial database</b> strip.")
p("The sample data runs from April 2026 to today:")
steps(["15 products, 7 example customers and 7 suppliers.",
         "About 150 invoices, shipped from all five warehouses.",
         "Around 40 purchase orders into North Dagon Main, with stock sent from there to the "
         "branch warehouses.",
         "Orders and purchase orders at every step, some overdue invoices, short-dated batches and "
         "low-stock items."], bullet=True)
steps(["Your administrator creates a second database (e.g. <i>ecl_trial</i>) with the sample data.",
       "To try things out, open <b>Database connection settings…</b> and enter the trial database name.",
       "Switch back to <i>ecl_inventory</i> afterwards. Check that the amber strip has gone."])
table([["Sample login", "Password", "Role"],
       ["admin", "test1234", "Admin"],
       ["manager", "test1234", "Manager"],
       ["rico1, rico2", "test1234", "Sales, Ri and Co"],
       ["euc1, euc2", "test1234", "Sales, Eucalyptus"],
       ["warehouse", "test1234", "Warehouse"]], [55, 40, 75])

h1("5.4 Installing a new version")
steps(["The administrator installs the new version on their own computer first.",
       "If the release notes say so, the administrator runs the database upgrade "
       "(<i>EucalyptusInventoryAdmin.exe upgrade-db</i>).",
       "Then install the new version on every other computer. A computer still on the old version "
       "shows a message asking to be updated."])
box("<b>Version 0.2</b> needs the database upgrade. Run it with the database <b>owner</b> "
    "connection (the one from Neon / the provider, not the ecl_app one), then update every PC on "
    "the same day: version 0.1 cannot work with the upgraded database.")

# ---------------------------------------------------------------------------------- Part 6
part("Part 6 · Problems and questions")
table([
    ["Problem", "What to do"],
    ["\"Cannot reach the database\"", "Check the internet connection. If it still fails, the "
     "office's internet address may have changed: ask the administrator to add it to the "
     "database's trusted sources."],
    ["\"Invalid username or password\"", "Check Caps Lock and the keyboard language. If you "
     "still cannot sign in, ask an Admin to reset your password (5.1)."],
    ["A button is missing", "Your role does not allow that action. Ask a Manager."],
    ["\"Not enough stock\"", "Some stock may be reserved for approved orders or too close to "
     "expiry. Check <b>Stock</b> and the <b>Available</b> column, or use another warehouse."],
    ["Invoice shows wrong company details", "Correct them in <b>Company Settings</b>. Reprinted "
     "invoices use the new details."],
    ["An invoice was entered by mistake", "Invoices cannot be deleted, so the record stays "
     "complete. Tell a Manager; record any refund or credit outside the system for now."],
    ["The dashboard looks out of date", "Press <b>F5</b> in the EOS Dashboard. Figures include "
     "invoices only, not draft orders."],
    ["A dashboard chart shows only one or two names", "The chart covers the chosen <b>Period</b> "
     "(This month by default). Early in a month only a few sales may exist yet: choose "
     "<b>Last 12 months</b> or another period."],
    ["\"The discounts come to …%\"", "The discount is above the Sales staff limit in Company "
     "Settings. Ask a Manager to enter the order or invoice."],
    ["The menu on the left has gone", "Click the menu button (three lines, top left) or press "
     "<b>Ctrl+M</b>."],
    ["Where is the Dashboard in the main app?", "Charts are only in the separate <b>EOS Dashboard</b> "
     "app (Managers and Admins), see Part 4."],
    ["\"The database needs upgrading\"", "Ask the administrator to run the database upgrade "
     "(5.4)."],
], [48, 122])
p("For anything else, contact your system administrator.")


def decorate(canv, doc):
    if doc.page == 1:
        canv.saveState()
        canv.setFillColor(GREEN)
        canv.rect(0, A4[1] - 8 * mm, A4[0], 8 * mm, stroke=0, fill=1)
        canv.restoreState()
        return
    canv.saveState()
    canv.setStrokeColor(colors.HexColor("#C9D3CE"))
    canv.line(20 * mm, 14 * mm, A4[0] - 20 * mm, 14 * mm)
    canv.setFont("Helvetica", 8)
    canv.setFillColor(GREY)
    canv.drawString(20 * mm, 9.5 * mm, "Inventory & Orders · User Guide")
    canv.drawRightString(A4[0] - 20 * mm, 9.5 * mm, f"Page {doc.page}")
    canv.setFillColor(GREEN)
    canv.rect(0, A4[1] - 4 * mm, A4[0], 4 * mm, stroke=0, fill=1)
    canv.restoreState()


doc = Doc(str(OUT), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
          bottomMargin=20 * mm, title="Inventory & Orders - User Guide", author="EOS Distribution")
doc.multiBuild(story, onFirstPage=decorate, onLaterPages=decorate)
print(f"Wrote {OUT}")
