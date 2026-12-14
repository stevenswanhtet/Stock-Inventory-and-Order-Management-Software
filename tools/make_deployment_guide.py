"""Build docs/Deployment-Guide.pdf: the administrator's guide to running the live system.

    python tools/make_deployment_guide.py [docs/Deployment-Guide.pdf]
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guide_pdf import (DARK, GREEN, GREY, ROOT, W, box, build, cover, h1, h2, note, p, part,  # noqa: E402
                       steps, story, table, tip)

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "Deployment-Guide.pdf")


BLANK = "&nbsp;<br/>&nbsp;"      # an empty table cell tall enough to write in by hand


def checklist(items):
    table([["", item] for item in items], [8, 162], header=False)     # the empty cell is the tick box


def diagram():
    """Staff PCs -> internet (encrypted) -> connection pool -> database, with backups beside it."""
    d = Drawing(W, 62 * mm)
    light, pale = colors.HexColor("#EAF5EE"), colors.HexColor("#F4F7F5")

    def node(x, y, w, h, title, sub, fill):
        d.add(Rect(x, y, w, h, rx=6, ry=6, fillColor=fill, strokeColor=GREEN, strokeWidth=1))
        d.add(String(x + w / 2, y + h - 15, title, textAnchor="middle", fontName="Helvetica-Bold",
                     fontSize=9, fillColor=DARK))
        for i, line in enumerate(sub):
            d.add(String(x + w / 2, y + h - 28 - 11 * i, line, textAnchor="middle", fontName="Helvetica",
                         fontSize=7.5, fillColor=GREY))

    def arrow(x1, y, x2, label):
        d.add(Line(x1, y, x2 - 6, y, strokeColor=GREEN, strokeWidth=1.4))
        d.add(Polygon([x2, y, x2 - 7, y + 3.5, x2 - 7, y - 3.5], fillColor=GREEN, strokeColor=GREEN))
        d.add(String((x1 + x2) / 2, y + 6, label, textAnchor="middle", fontName="Helvetica",
                     fontSize=7, fillColor=GREY))

    y, h = 70, 80
    node(0, y, 110, h, "Staff PCs",
         ["Main app + EOS Dashboard", "10-30 Windows / Mac", "office or outside"], pale)
    node(195, y, 115, h, "Connection pool",
         ["DigitalOcean, port 25061", "shares ~15 connections", "among all PCs"], light)
    node(350, y, 132, h, "PostgreSQL database",
         ["DigitalOcean, Singapore", "Basic 1 GiB, 10 GiB disk", "one node"], light)
    arrow(110, y + h / 2, 195, "internet, encrypted")
    arrow(310, y + h / 2, 350, "")
    node(350, 0, 132, 52, "Backups", ["DigitalOcean: daily, 7 days", "You: monthly copy offline"], pale)
    d.add(Line(416, 52, 416, y, strokeColor=GREEN, strokeWidth=1, strokeDashArray=[3, 2]))
    node(0, 0, 165, 52, "Admin PC only", ["owner (doadmin) connection", "for setup, upgrades, backups"], pale)
    story.extend([d, Spacer(1, 6 * mm)])


cover("Deployment Guide", "Setting up and running the live system: setup, security, backups, "
      "resilience and checklists", "For the administrator and deputy · personal copy, keep private")

# ---------------------------------------------------------------------------------- Part 1
part("Part 1 · The short answer")

h1("1.1 Is DigitalOcean's Basic plan enough for the long term?")
box("<b>Yes, with two conditions.</b> A DigitalOcean managed PostgreSQL database on the Basic plan "
    "(1 GiB memory, 1 vCPU, 10 GiB disk, Singapore) can run this system for 10-30 computers for "
    "years, <b>if</b> (1) staff PCs connect through DigitalOcean's <b>connection pool</b>, and "
    "(2) you keep an eye on <b>disk space</b>. Both are covered step by step "
    "in this guide.")
p("Why the conditions:")
table([
    ["Limit of the 1 GiB plan", "What it means for you", "What to do"],
    ["About 22 connections at once (25 per GiB of memory, 3 kept by DigitalOcean)",
     "Each running copy of the app keeps 1-2 connections open, up to 5 when busy. 30 PCs connecting "
     "directly could run out, and the next person would see \"cannot reach the database\".",
     "Use the <b>connection pool</b> (3.5). Hundreds of app windows then share about 15 real "
     "connections. Version 0.2 was tested this way."],
    ["10 GiB disk",
     "Sales, stock and invoices are small: years of normal use fit in well under 1 GiB. "
     "File attachments are switched off in 0.2, so the disk fills very slowly.",
     "Set a disk alert at 80% (6.6). Add storage in 10 GiB steps when needed (about US$2 a month "
     "each). Storage cannot be made smaller again."],
    ["One node (no standby)",
     "If the server fails or restarts for maintenance, the app stops working for a few minutes "
     "(rarely longer) until it is back. No data is lost.",
     "Choose a maintenance time outside office hours (3.2). Add a standby node later if downtime "
     "starts to cost real money (6.4)."],
    ["Shared, small processor",
     "Fine for everyday work. Big dashboard periods (\"last 12 months\") on years of data take "
     "longer.",
     "If it feels slow for weeks, resize to 2 GiB in a few clicks (6.5). No data is lost."],
], [44, 70, 56])
p("Data volume estimate for EOS Distribution:")
table([
    ["What", "Size", "Per year (example)"],
    ["Invoices, orders, stock movements, audit log", "a few KB per invoice",
     "1,000 invoices a month: about 100-200 MB a year"],
    ["Company logo and MMQR picture", "under 1 MB", "once"],
], [60, 45, 65])
tip("File attachments on orders are switched off in version 0.2 to protect the 10 GiB. Keep "
    "customers' order documents in a shared folder (for example Google Drive) and write where they "
    "are in the order's <b>Note</b>.")

h1("1.2 What it costs")
p("Prices from DigitalOcean's published price list and pricing guides in December 2026 (US dollars, "
  "before any local tax). Always check the price shown in the DigitalOcean console when you create "
  "or change something; prices can change.")
table([
    ["Item", "Monthly", "Yearly", "When"],
    ["PostgreSQL Basic, 1 GiB memory, 10 GiB disk", "about $15", "about $182", "From day one"],
    ["Extra disk, per 10 GiB", "about $2.10", "about $25", "When the disk alert says so"],
    ["Resize to 2 GiB memory (about 44 connections)", "about $30", "about $360",
     "If it gets slow or you outgrow the pool"],
    ["Standby node (automatic failover)", "about the same again", "doubles the bill",
     "If a few minutes of downtime becomes too costly"],
    ["Daily backups and 7-day point-in-time restore", "included", "included", "Always on"],
    ["Password manager (e.g. Bitwarden for 2 people)", "free-$4", "free-$48", "From day one"],
    ["Code-signing certificate (removes install warnings)", "-", "about $100-400",
     "Optional, for version 1.0"],
], [70, 30, 30, 40])
p("Realistic first year: <b>about US$190-220</b>. With growth (2 GiB, extra disk): about US$400 a year.")

h1("1.3 Who is responsible for what")
table([
    ["DigitalOcean does", "You (and your deputy) do"],
    ["Runs the server, the operating system and PostgreSQL", "Keep the DigitalOcean account safe (2FA)"],
    ["Installs security patches", "Keep passwords in a password manager"],
    ["Takes a backup every day and keeps 7 days", "Take your own monthly copy, and test it"],
    ["Encrypts connections and stored data", "Keep staff PCs locked, encrypted and updated"],
    ["Replaces failed hardware", "Add and remove staff accounts on time"],
    ["Sends alerts you set up", "Read the alerts and act on them"],
    ["", "Install app updates on all PCs the same day"],
    ["", "Pay the bill (an expired card can switch the database off)"],
], [85, 85])

h1("1.4 The decisions you made, and what they mean")
table([
    ["Decision", "Consequence", "Can it change later?"],
    ["Managed database at DigitalOcean, Basic plan, Singapore",
     "Low cost, no server to maintain. Data is stored in Singapore, outside Myanmar.",
     "Yes: resize up at any time; move provider with a backup and restore."],
    ["Database open to the internet, protected by encryption and a strong password",
     "Staff can work from the office, home or on the road with no extra setup. Anyone on the "
     "internet can <i>try</i> to connect, so the password and the PCs that hold it must be "
     "guarded (Part 4).",
     "Yes: if the office gets a fixed IP address, add it as a trusted source and use a VPN for "
     "outside work (4.8)."],
    ["Two administrators: you and one deputy",
     "No single point of failure if one of you is ill, travelling or leaves.",
     "Keep it at two; never more than three."],
    ["Mistaken invoices are cancelled by Managers",
     "Stock comes back, figures stay correct, the record stays visible.", "-"],
    ["Accounts lock after 5 wrong passwords until an Admin unlocks",
     "Strong protection against guessing; occasional calls to unlock.", "Yes, in a later version."],
], [48, 77, 45])

h1("1.5 The ten rules")
steps([
    "Turn on two-factor sign-in (2FA) for DigitalOcean and GitHub, for both administrators.",
    "Keep every password in a password manager. Never in email, chat, paper on the desk or a "
    "spreadsheet.",
    "The <b>doadmin</b> (owner) connection lives only on the administrators' PCs. Staff PCs get "
    "<b>ecl_app</b> only.",
    "Every PC with the app has a Windows/Mac password, locks itself after a few minutes, and has "
    "its disk encrypted (BitLocker / FileVault).",
    "Every person has their own app login. No shared logins.",
    "When someone leaves, disable their account the same day.",
    "When a PC with the app is lost or stolen, change the ecl_app password the same day (4.5).",
    "Take your own backup every month and before every upgrade; test restoring it every 3 months.",
    "Set alerts for disk, memory and the monthly bill, sent to both administrators.",
    "Update all PCs to a new version on the same day, after a backup.",
])

# ---------------------------------------------------------------------------------- Part 2
part("Part 2 · Before you start")

h1("2.1 How the pieces fit together")
diagram()
p("Every PC talks to the database over the internet. The connection is encrypted (TLS, the same "
  "protection as online banking). There is no server in the office to look after.")

h1("2.2 What you need")
table([
    ["Item", "Why", "Notes"],
    ["A company email address you control, e.g. it@ or admin@",
     "DigitalOcean and GitHub accounts belong to it, not to a person.",
     "Both administrators should be able to read it."],
    ["A company payment card", "DigitalOcean bills monthly.",
     "Note the expiry date in the calendar; renew before it runs out."],
    ["A password manager", "Stores the database and account passwords safely and shares them "
     "between you and your deputy.", "Bitwarden (free for 2 people) or 1Password."],
    ["An authenticator app on each administrator's phone", "Two-factor sign-in.",
     "Google Authenticator, Microsoft Authenticator or the password manager's own."],
    ["The administrator PC (Windows)", "Runs the one-time setup, upgrades and backups.",
     "Encrypted disk, up to date, not shared."],
    ["The app zip files for version 0.2", "Installed on every PC.",
     "Keep a copy of every version you install (5.5)."],
    ["pgAdmin 4 (free) on the administrator PC", "To take and test backups (Part 5).",
     "Download only from pgadmin.org."],
    ["A USB drive (encrypted) or a company cloud drive folder", "To keep your monthly backups.",
     "Not on the same PC only."],
], [52, 62, 56])

h1("2.3 What to store in the password manager")
p("Create one shared folder (a \"collection\" or \"vault\") for you and your deputy, called "
  "<i>EOS Inventory</i>, with these entries:")
table([
    ["Entry", "Contains", "Who needs it"],
    ["DigitalOcean account", "Email, password, 2FA recovery codes", "Both administrators"],
    ["DB owner (doadmin)", "Full connection string from DigitalOcean", "Both administrators, nobody else"],
    ["DB app login (ecl_app)", "Password, host, port 25061, pool name",
     "Typed into each PC; staff never see it"],
    ["App Admin logins", "Your own app username and password (each keeps their own)", "Each person"],
    ["GitHub account", "Email, password, 2FA recovery codes", "Both administrators"],
    ["Backup encryption password", "The password for the monthly backup files", "Both administrators"],
], [45, 75, 50])
note("If you lose the DigitalOcean password <i>and</i> the 2FA phone <i>and</i> the recovery codes, "
     "getting the account back can take days. Print the 2FA recovery codes and keep them in a "
     "locked drawer or safe, away from the office PCs.")

# ---------------------------------------------------------------------------------- Part 3
part("Part 3 · Setting up, step by step")
p("Allow an afternoon. Do it on the administrator PC, with your deputy watching if possible so "
  "two people have seen it done.")

h1("3.1 Create the DigitalOcean account safely")
steps([
    "Go to <b>digitalocean.com</b> and sign up with the company email address. Use a long, unique "
    "password from the password manager.",
    "Add the company card under <b>Billing</b>.",
    "Turn on two-factor sign-in: click your avatar → <b>My Account</b> → <b>Security</b> → "
    "<b>Two-factor authentication</b>. Scan the code with the authenticator app. Save the "
    "recovery codes in the password manager and print one copy.",
    "<b>Billing → Billing alerts</b>: set an alert at, for example, <b>$25</b>. You then hear about "
    "any surprise cost.",
    "Invite your deputy: <b>Settings → Team</b> → invite their email. Give them full access "
    "(Owner or Member with all permissions) so they can act if you are away. Ask them to turn on "
    "2FA on their own login straight away.",
])
tip("Never share one DigitalOcean login between two people. Each has their own login and 2FA, and "
    "DigitalOcean's activity history then shows who did what.")

h1("3.2 Create the database")
steps([
    "Click <b>Create → Databases</b>.",
    "Region: <b>Singapore (SGP1)</b>. It is the closest to Myanmar, so the app feels fastest.",
    "Engine: <b>PostgreSQL</b>, the newest version offered.",
    "Plan: <b>Basic</b> (shared CPU), <b>1 GiB RAM / 1 vCPU / 10 GiB disk</b>. Nodes: <b>1</b> "
    "(no standby for now).",
    "Name: for example <i>eos-inventory-db</i>. Project: your company project.",
    "Click <b>Create database cluster</b>. It takes 5-10 minutes.",
    "While it is created, the page offers <b>Secure this database cluster</b> (trusted sources). "
    "You decided to keep it open to the internet, so <b>skip</b> this step (or click "
    "<b>Allow all</b> if asked). Part 4 explains how the data stays protected.",
    "Open the cluster → <b>Settings → Maintenance window</b>. Choose a weekly time outside office "
    "hours. The time is in UTC; Myanmar is UTC+6:30. For example <b>Saturday 21:00 UTC</b> is "
    "<b>Sunday 03:30</b> in Myanmar.",
])

h1("3.3 Create the database and the app login")
steps([
    "Open the cluster → <b>Users &amp; Databases</b>.",
    "Under <b>Databases</b> click <b>Add new database</b>, name it <b>ecl_inventory</b>.",
    "Under <b>Users</b> click <b>Add new user</b>, name it <b>ecl_app</b>. DigitalOcean creates a long "
    "random password. Click <b>show</b>, copy it into the password manager entry <i>DB app login "
    "(ecl_app)</i>.",
    "Go to <b>Overview → Connection details</b>. Choose <b>Connection string</b>, database "
    "<b>ecl_inventory</b>, user <b>doadmin</b>. Copy the whole line (it starts with "
    "<i>postgresql://doadmin:</i> and ends with <i>?sslmode=require</i>) into the entry "
    "<i>DB owner (doadmin)</i>.",
])
note("Creating <b>ecl_app</b> in the DigitalOcean screen (not letting the app create it) matters: "
     "DigitalOcean then knows its password, which the connection pool needs, and you can change the "
     "password later with one click (4.5).")

h1("3.4 Prepare the database (one-time command)")
p("The app comes with a small administrator tool, <b>EucalyptusInventoryAdmin.exe</b>, in the same "
  "folder as the app. It creates the tables, the first Admin login, the departments and "
  "warehouses, and sets the restricted rights of <i>ecl_app</i>.")
steps([
    "Install the app on the administrator PC (User Guide 1.3).",
    "Open the folder where it is installed (for example <i>C:\\Program Files\\EucalyptusInventory</i>, "
    "or the folder you unzipped).",
    "Click in the address bar at the top of the folder window, type <b>cmd</b> and press Enter. A "
    "black Command Prompt window opens in that folder.",
    "Type the line below, replacing the two parts in angle brackets with the values from the "
    "password manager. Keep the double quotes. Press Enter.",
])
box('<font face="Courier" size="8.5">EucalyptusInventoryAdmin.exe setup-live --owner-url '
    '"&lt;doadmin connection string&gt;" --app-password "&lt;ecl_app password&gt;"</font>')
steps([
    "It asks you to choose a password for the app's <b>admin</b> login (type it twice; nothing "
    "shows while you type). Save it in the password manager.",
    "Wait for <i>Live database ready</i>. It prints a connection line for staff PCs; you can ignore "
    "it, because staff PCs will use the pool from step 3.5 instead.",
    "It may also print <i>Note: ecl_app already exists and this login may not change its "
    "password</i>. That is normal on DigitalOcean: the password stays the one DigitalOcean showed "
    "you in 3.3.",
    "Close the window. If you see an error, read it slowly: most often a quote is missing or a "
    "password was pasted with a space at the end.",
])
tip("Paste with a right-click in the Command Prompt window (Ctrl+V also works in Windows 10 and 11).")

h1("3.5 Create the connection pool")
steps([
    "Open the cluster → <b>Connection pools</b> → <b>Create a connection pool</b>.",
    "Pool name: <b>ecl_pool</b>. Database: <b>ecl_inventory</b>.",
    "Mode: <b>Transaction</b>. This cannot be changed later; if you choose wrongly, delete the pool "
    "and create it again.",
    "Pool size: <b>15</b>. This leaves a few connections for you (backups, upgrades) and DigitalOcean.",
    "User: <b>ecl_app</b>. If DigitalOcean offers <i>Use inbound user</i>, that also works, since "
    "every PC signs in as ecl_app.",
    "Click <b>Create pool</b>, then open its <b>Connection details</b>. Note the <b>host</b>, the "
    "<b>port (25061)</b> and the <b>database</b> (the pool name, <i>ecl_pool</i>) in the password "
    "manager entry for ecl_app.",
])
note("Staff PCs must use the <b>pool</b> details (port 25061, database ecl_pool), not the direct "
     "ones (port 25060). The direct port is only for the administrator's setup, upgrades and backups.")

h1("3.6 Connect each PC")
p("On every PC, install the app (User Guide 1.3), then on the sign-in screen click "
  "<b>Database connection settings…</b> and enter:")
table([
    ["Field", "Value"],
    ["Type", "Shared PostgreSQL server"],
    ["Server host", "the pool's host, e.g. eos-inventory-db-do-user-…-0.d.db.ondigitalocean.com"],
    ["Port", "25061"],
    ["Database", "ecl_pool"],
    ["DB user", "ecl_app"],
    ["DB password", "the ecl_app password (type it yourself; do not send it to staff)"],
    ["SSL mode", "require"],
], [40, 130])
steps(["Click <b>Test connection</b>, then <b>Save</b>.",
       "On Windows the saved connection is encrypted with that Windows user's key. On a Mac it is "
       "stored in a settings file, so the Mac's FileVault disk encryption matters even more.",
       "Do the administrator PC too: from now on, it also uses the pool for everyday work."],
      bullet=True)

h1("3.7 First sign-in and company setup")
steps([
    "Sign in as <b>admin</b> and choose a new password when asked.",
    "Follow <b>User Guide Part 2</b> (company settings, warehouses, users, suppliers, products, "
    "customers, opening stock).",
    "Create a personal Admin login for yourself and one for your deputy. Use those day to day; keep "
    "the original <b>admin</b> login in the password manager as a spare.",
    "Create everyone else's logins with the lowest role that lets them do their job.",
])

h1("3.8 A trial database for training (optional)")
p("A second database on the same cluster, filled with sample data, lets new staff practise without "
  "touching real records. It costs nothing extra.")
steps([
    "In <b>Users &amp; Databases</b>, add a database named <b>ecl_trial</b>.",
    "Take the doadmin connection string and change <i>/ecl_inventory?</i> at the end to "
    "<i>/ecl_trial?</i>.",
    "Run the setup command again with that string, the <b>same</b> ecl_app password, and "
    "<b>--demo</b> at the end.",
    "Create a second pool: name <b>ecl_trial_pool</b>, database ecl_trial, Transaction, size "
    "<b>2</b>, user ecl_app.",
    "To practise, a PC changes <b>Database</b> to <i>ecl_trial_pool</i>. Every screen then shows the "
    "amber <b>Trial database</b> strip. Change it back afterwards.",
])
note("Always use the same ecl_app password for the trial setup. The login is shared by both "
     "databases, and a different password would lock every office PC out of the real database.")

h1("3.9 Before going live")
checklist([
    "2FA on for both administrators (DigitalOcean and GitHub).",
    "Billing alert set; card expiry in the calendar.",
    "Alerts set for disk, memory and CPU (6.6).",
    "Maintenance window outside office hours.",
    "All passwords in the shared password manager folder; recovery codes printed and locked away.",
    "Company Settings complete; a test invoice looks right (then cancel it).",
    "Every PC: own Windows login with password, screen lock, BitLocker / FileVault on.",
    "Every staff member has their own app login and has changed the temporary password.",
    "First backup taken with pgAdmin and restored once as a test (Part 5).",
    "The deputy has read this guide and done one backup themselves.",
])

# ---------------------------------------------------------------------------------- Part 4
part("Part 4 · Security")

h1("4.1 What protects the data")
table([
    ["Layer", "What it stops"],
    ["Encrypted connection (TLS)", "Nobody on the office Wi-Fi, the internet provider or the "
     "network in between can read or change the data on its way."],
    ["Long random database password (ecl_app)", "Strangers on the internet cannot connect. "
     "Guessing a 30-character random password is not practical."],
    ["Restricted ecl_app login", "Even with that password, nobody can change the database "
     "structure, delete the audit log or rewrite the stock history."],
    ["Personal app logins and roles", "Each person sees and does only what their role allows. "
     "5 wrong passwords lock the account until an Admin unlocks it."],
    ["Audit log", "Every change is recorded with who and when, and cannot be edited from the app."],
    ["DigitalOcean 2FA and team logins", "Nobody can delete the database or download its backups "
     "without the administrator's phone."],
    ["Daily backups + your monthly copy", "Mistakes, a bad update or a lost account can be undone."],
], [55, 115])

h1("4.2 The honest risks")
p("The system is well protected for a company of this size, but you should know where the weak "
  "points are, so you can guard them.")
table([
    ["Risk", "Likelihood", "How to reduce it"],
    ["A laptop with the app is lost or stolen, and someone reads the saved database password",
     "Medium", "Disk encryption and a Windows/Mac password on every PC; change the ecl_app password "
     "the same day (4.5)."],
    ["Someone technical uses the ecl_app password outside the app",
     "Low", "They could read everything and bypass role limits (not the audit log or stock history). "
     "Keep the password off paper and chat; change it when trusted people leave."],
    ["A phishing email steals the DigitalOcean password", "Medium",
     "2FA stops it. Always type digitalocean.com yourself; never click a sign-in link in an email."],
    ["The card expires and the bill is not paid", "Medium",
     "Calendar reminder; billing email goes to an inbox both of you read. DigitalOcean warns "
     "before suspending, but do not test it."],
    ["A staff member shares their app password", "Medium",
     "Explain that sales are credited to the login; shared logins are a disciplinary matter."],
    ["Ransomware on an office PC", "Low-medium",
     "The data is in the cloud, not on the PC. Reinstall the PC, reconnect. Keep Windows updated."],
    ["Both administrators unavailable", "Low",
     "The handover sheet (Part 10) and the printed recovery codes in the safe."],
], [62, 22, 86])

h1("4.3 Computers that run the app")
steps([
    "<b>Windows:</b> each person signs in to Windows with their own account and password (or PIN). "
    "Turn on <b>BitLocker</b> (Windows Pro) or <b>Device encryption</b> (Windows Home): Settings → "
    "Privacy &amp; security → Device encryption. Save the recovery key in the password manager.",
    "<b>Mac:</b> turn on <b>FileVault</b> (System Settings → Privacy &amp; Security → FileVault). "
    "This matters more on a Mac, because the saved connection there is not separately encrypted.",
    "Screen lock after 5 minutes. Staff lock with <b>Windows+L</b> (Mac: Control+Command+Q) when "
    "they walk away.",
    "Keep Windows Update and macOS updates on. Use Windows 11 (Windows 10 is no longer supported "
    "without paid extended updates).",
    "Use the built-in Microsoft Defender; do not install \"cleaner\" or \"booster\" tools.",
    "Only install the app from the zip files you downloaded from your own GitHub build "
    "(7.2). Never from a USB stick handed over by someone, or a link in a message.",
], bullet=True)

h1("4.4 Passwords and accounts")
steps([
    "App passwords: at least 8 characters with letters and numbers (the app insists). Ask Admins "
    "and Managers for 12 or more.",
    "The temporary password from <b>New user</b> or <b>Reset password</b> is given in person or by "
    "phone, never in a group chat.",
    "A locked account is a signal. Before unlocking, ask the person whether they typed the wrong "
    "password. If they did not, someone may be guessing: reset their password and look at the Audit Log.",
    "Review <b>Users &amp; Roles</b> every month: disable anyone who has left, check nobody has a "
    "higher role than they need.",
], bullet=True)

h1("4.5 When a PC is lost or stolen, or a trusted person leaves")
p("Do this <b>the same day</b>. Every PC will stop connecting until you enter the new password, so "
  "if possible do it at the end of the working day.")
steps([
    "In the app, <b>Users &amp; Roles</b>: disable the app login of the person concerned (if they "
    "left) or reset it (if only the PC was lost).",
    "In DigitalOcean: cluster → <b>Users &amp; Databases</b> → next to <b>ecl_app</b> click "
    "<b>More → Reset password</b>. Copy the new password into the password manager.",
    "The connection pool picks up the new password by itself. If PCs still cannot connect after "
    "10 minutes, open <b>Connection pools</b>, click the pool's <b>More → Edit</b> and save it "
    "again with user ecl_app.",
    "On every remaining PC: <b>Database connection settings…</b> → type the new <b>DB password</b> → "
    "<b>Test connection</b> → <b>Save</b>.",
    "Look at the <b>Audit Log</b> for anything done by that login since the loss.",
    "If the PC also held the <b>doadmin</b> connection (an administrator PC), change the doadmin "
    "password the same way, and the DigitalOcean account password.",
])
tip("The admin tool also has <i>new-app-password</i>, which changes the password with a command. On "
    "DigitalOcean use the <b>Reset password</b> button instead, so DigitalOcean and its connection "
    "pool always know the current password.")

h1("4.6 GitHub (where the app is built)")
steps([
    "The app's code and the Windows and Mac builds live in your GitHub repository. Whoever controls "
    "it controls what gets installed on every PC.",
    "Turn on 2FA on GitHub for both administrators; keep the repository <b>private</b>.",
    "Only download app zips from your repository's own build page.",
], bullet=True)

h1("4.7 Customer and company information")
steps([
    "The database holds customer names, addresses, phone numbers, prices and payments. Treat "
    "exports (CSV files, PDFs) like paper files: do not leave them on shared PCs or send them to "
    "personal email.",
    "The data is stored in Singapore. If a customer or authority asks where data is kept, that "
    "is the answer.",
    "Ask your accountant how many years invoices and payment records must be kept in Myanmar, and "
    "keep your yearly backups at least that long.",
], bullet=True)

h1("4.8 Later: closing the database to the internet")
p("If the office gets a <b>fixed (static) IP address</b> from its internet provider (ask them; it "
  "often costs a small monthly fee), security can be tightened:")
steps([
    "Add the office IP under <b>Settings → Trusted sources</b>. From then on, only the office can "
    "reach the database at all.",
    "For staff outside the office, set up a VPN such as Tailscale on their laptops and on one "
    "always-on office PC, so they appear to come from the office.",
    "This removes most of the risk in 4.2, at the cost of a little more setup.",
])

# ---------------------------------------------------------------------------------- Part 5
part("Part 5 · Backups and recovery")

h1("5.1 What DigitalOcean does for you")
steps([
    "A full backup every day, kept for 7 days, plus <b>point-in-time recovery</b>: you can go back "
    "to any minute in the last 7 days.",
    "A restore creates a <b>new</b> database cluster with a <b>new host name</b>. The old one keeps "
    "running until you delete it. After a restore you must create the pool again and change the "
    "<b>Server host</b> on every PC.",
    "These backups disappear if the DigitalOcean account is closed, suspended for an unpaid bill "
    "or taken over. That is why you also keep your own copy.",
], bullet=True)

h1("5.2 Your own monthly backup (with pgAdmin)")
p("Once a month, and <b>always before installing a new version</b>. About 10 minutes.")
h2("The first time: connect pgAdmin")
steps([
    "Install <b>pgAdmin 4</b> from pgadmin.org on the administrator PC.",
    "Open it, right-click <b>Servers → Register → Server…</b>. Name: <i>EOS live</i>.",
    "Tab <b>Connection</b>: Host = the direct host (from the doadmin string, the part after @ and "
    "before :), Port = <b>25060</b>, Maintenance database = <b>defaultdb</b>, Username = "
    "<b>doadmin</b>, Password = the doadmin password. Tab <b>Parameters</b> (or SSL): SSL mode = "
    "<b>require</b>. Save.",
])
h2("Every month")
steps([
    "In pgAdmin open <b>EOS live → Databases</b>, right-click <b>ecl_inventory → Backup…</b>.",
    "Filename: for example <i>ecl_inventory-2026-12-31.backup</i>. Format: <b>Custom</b>. Click "
    "<b>Backup</b> and wait for the green message.",
    "Put the file in an encrypted place: a password-protected 7-Zip archive (AES-256, the backup "
    "encryption password from the password manager) or an encrypted USB drive.",
    "Keep two copies in two places: for example the encrypted USB in the office safe and a "
    "company cloud drive folder.",
    "Keep the last 12 monthly copies and one copy per year for as long as your accountant advises.",
])
note("A backup file contains <b>everything</b>: customers, prices, payments, user logins (passwords "
     "are stored scrambled, not readable). Treat it like the company's cash box key.")

h1("5.3 Test the backup every 3 months")
p("A backup that has never been restored is only a hope. Every quarter:")
steps([
    "In DigitalOcean <b>Users &amp; Databases</b>, add a database named <b>ecl_restore_test</b>.",
    "In pgAdmin, refresh, right-click <b>ecl_restore_test → Restore…</b>, choose the latest backup "
    "file, and click <b>Restore</b>. Ignore warnings about roles that already exist.",
    "Check it: in pgAdmin open <b>ecl_restore_test → Schemas → public → Tables</b>, right-click "
    "<b>invoices → View/Edit Data → Last 100 Rows</b>. You should see the latest invoices up to the "
    "backup date.",
    "Delete <b>ecl_restore_test</b> in DigitalOcean afterwards (it uses disk space).",
    "Write the date and result in your log (Part 9).",
])

h1("5.4 What to do when something goes wrong")
table([
    ["What happened", "What to do"],
    ["One wrong invoice or payment", "Not a backup matter. Cancel the invoice or void the payment "
     "in the app (User Guide 3.6)."],
    ["Many records damaged today (a mistake or misuse)",
     "DigitalOcean: cluster → <b>Backups</b> → <b>Restore from backup</b>, choose a time just before "
     "the problem. A new cluster is created. Create the pool on it again, then change the Server "
     "host on every PC. Keep the old cluster until you have checked, then delete it."],
    ["The database is unavailable for more than an hour",
     "Check status.digitalocean.com. If DigitalOcean has an outage, wait; use the paper fallback "
     "(6.1). Your data is safe."],
    ["The DigitalOcean account is lost or suspended",
     "Create a new account or database (Part 3), then restore your latest monthly backup with "
     "pgAdmin into the new <i>ecl_inventory</i> before running anything else; then pool and PCs. "
     "Work since that backup must be re-entered from paper copies or PDFs."],
    ["A PC breaks or gets a virus", "Nothing is lost. Reinstall Windows, install the app, "
     "reconnect (3.6)."],
    ["An app update goes wrong", "Restore the backup you took just before the update (that is why "
     "it is mandatory), and reinstall the previous version from your saved zips."],
], [50, 120])

h1("5.5 Other things to keep a copy of")
steps([
    "The app zips of every version you install (Windows and Mac).",
    "The company logo and MMQR picture files.",
    "A readable copy of all the data: Company Settings → <b>Export all data to Excel…</b> → "
    "All time, once a month with your pgAdmin backup. Unlike the backup, you can open it in "
    "Excel without any database; it cannot be used to rebuild the database.",
    "This guide, the User Guide and the handover sheet (Part 10), printed.",
    "The password manager's emergency kit (most offer one), printed and locked away.",
], bullet=True)

# ---------------------------------------------------------------------------------- Part 6
part("Part 6 · Keeping it running")

h1("6.1 When the internet is down")
p("The app needs the internet; it has no offline mode. Plan for it:")
steps([
    "Keep a phone with a mobile data plan that can act as a <b>hotspot</b>. A laptop can connect "
    "to it in a minute and carry on working. Test this once.",
    "If several PCs are affected, consider a second internet line from a different provider, or a "
    "4G/5G router as a backup.",
    "Keep a <b>paper fallback</b>: a numbered invoice book and a stock-out sheet. When the internet "
    "returns, enter them with <b>New invoice</b>, setting the <b>Invoice date</b> to the real date.",
    "Put the office router on a small UPS (battery) so short power cuts do not take the "
    "internet down. Laptops ride through power cuts on their own battery.",
], bullet=True)

h1("6.2 When DigitalOcean is doing maintenance")
p("Once a week, during the window you chose, DigitalOcean may install updates. With one node this "
  "can stop the database for a short time, usually seconds to a few minutes. The app shows "
  "\"cannot reach the database\"; wait a minute and try again. Nothing is lost. Bigger updates are "
  "announced by email beforehand.")

h1("6.3 Slowness")
steps([
    "First check the internet: does a website open quickly on the same PC?",
    "Then DigitalOcean → cluster → <b>Insights</b>: if CPU stays above 80% or memory above 90% "
    "during office hours for days, it is time to resize.",
    "Very large dashboard periods are the slowest screens; a shorter period is faster.",
], bullet=True)

h1("6.4 A standby node")
p("A standby node is a second copy of the database that takes over within seconds if the first "
  "fails. It roughly doubles the cost. Add it when a few minutes of downtime in office hours would "
  "cost more than about US$15 a month in lost work: cluster → <b>Settings → Cluster configuration "
  "→ Add standby node</b>. No change is needed on the PCs.")

h1("6.5 Growing: resize and storage")
table([
    ["Sign", "Action", "Effect on staff"],
    ["Disk above 80%", "Settings → Cluster configuration → add 10 GiB of storage.",
     "None; done in the background."],
    ["CPU or memory high for weeks, or app slow at busy times",
     "Resize to 2 GiB memory / 1 vCPU (about $30) or higher.",
     "A few minutes of downtime; do it after hours."],
    ["\"Cannot reach the database\" when many people are working, but internet is fine",
     "Check the pool in Insights; raise the pool size by a few, or resize the cluster.",
     "None."],
], [52, 70, 48])
note("You can resize up at any time. Storage cannot be reduced again, so add it only when the "
     "alert tells you to.")

h1("6.6 Alerts to set up")
p("DigitalOcean → <b>Monitoring → Alerts → Create alert policy</b> (or the cluster's <b>Insights</b> "
  "tab). Send each one to both administrators' email.")
table([
    ["Alert", "Condition", "Why"],
    ["Disk usage", "above 80% for 5 minutes", "Time to add storage before it is full."],
    ["Memory", "above 90% for 30 minutes", "The plan may be too small."],
    ["CPU", "above 80% for 30 minutes", "The plan may be too small, or something is stuck."],
    ["Billing", "over $25 in a month", "Unexpected cost."],
], [30, 50, 90])

h1("6.7 The people side of resilience")
steps([
    "Two administrators who have both done each task at least once: setup of a PC, unlocking, a "
    "backup, a restore test, an update.",
    "A printed copy of the handover sheet (Part 10) in the office safe.",
    "A short note in the staff guide on what to do if the app does not connect: check the internet, "
    "try the hotspot, then call an administrator.",
], bullet=True)

# ---------------------------------------------------------------------------------- Part 7
part("Part 7 · Updating the app")

h1("7.1 How to install a new version")
box("These steps are for the <b>shared database</b> on DigitalOcean. The local demo database "
    "on a single PC upgrades itself: just install the new version and sign in.")
p("If the release notes say <b>no database upgrade needed</b>, skip steps 6 and 7, and the other "
  "PCs can be updated over a few days instead of the same day.")
steps([
    "Read what changed (the CHANGELOG in the repository, or what the developer tells you). Note "
    "whether it says <b>database upgrade needed</b>.",
    "Choose a quiet time (Saturday afternoon or after hours). Tell staff the app will be "
    "unavailable for an hour.",
    "Take a backup with pgAdmin (5.2). Do not skip this.",
    "Install the new version on the administrator PC.",
    "Open the new version and sign in. If a database upgrade is needed, the app shows "
    "<b>Database upgrade needed</b>. Click <b>Upgrade now (administrator)…</b>.",
    "Paste the <b>doadmin</b> connection string (from your password manager, or DigitalOcean → "
    "your database → Overview → Connection details → Public network, Connection string, database "
    "ecl_inventory, user doadmin). Tick <b>I have taken a backup</b> and click <b>Upgrade</b>. "
    "It takes a few seconds; the string is not saved.",
    "Click OK on <b>Database upgraded</b> and sign in as usual.",
])
note("The same can be done from the Command Prompt in the install folder (3.4), for example if "
     "the window gives an error you want to send to the developer:")
box('<font face="Courier" size="8.5">EucalyptusInventoryAdmin.exe upgrade-db --owner-url '
    '"&lt;doadmin connection string&gt;"</font>')
steps([
    "Open the app on the administrator PC and check a few screens.",
    "Install the new version on every other PC the same day. A PC still on the old version shows a "
    "message asking to be updated and will not open.",
], start=8)

h1("7.2 Where the new version comes from")
p("Each version is built automatically on GitHub (Windows and Mac). Download the zip files from "
  "the build's page, keep a copy of them (5.5), and install from those.")

h1("7.3 Install warnings")
table([
    ["Computer", "What you see", "What to do"],
    ["Windows", "\"Windows protected your PC\" (SmartScreen)",
     "Click <b>More info → Run anyway</b>. Only for zips from your own build."],
    ["Mac (macOS 15 and later)", "\"Apple could not verify…\"",
     "Click <b>Done</b>, then System Settings → Privacy &amp; Security → <b>Open Anyway</b>."],
    ["Mac (older)", "\"cannot be opened because the developer cannot be verified\"",
     "Right-click the app → <b>Open</b> → <b>Open</b>."],
], [35, 60, 75])
p("These warnings appear because the app is not signed with a paid certificate. For version 1.0 "
  "you can buy a Windows code-signing certificate and an Apple Developer membership (about US$99 a "
  "year) so the warnings disappear.")

h1("7.4 Other updates")
steps([
    "<b>PostgreSQL version:</b> DigitalOcean applies small updates itself. A major version (e.g. 17 "
    "to 18) is your choice: take a backup, upgrade the trial database first if you have one, then "
    "the real one (cluster → Settings → Upgrade). Each major version is supported for about 5 years.",
    "<b>Windows and macOS:</b> keep automatic updates on.",
    "<b>Version numbers:</b> 0.1 was the first version, this is 0.2, and the version for the whole "
    "company will be 1.0.",
], bullet=True)

# ---------------------------------------------------------------------------------- Part 8
part("Part 8 · People")

h1("8.1 A new member of staff")
checklist([
    "Decide the role (the lowest that lets them do the job) and, for Sales, the department.",
    "Users &amp; Roles → New user; give the temporary password in person.",
    "Their PC: own Windows login, screen lock, encryption, app installed and connected (3.6).",
    "Show them the User Guide (F1 in the app) and let them practise in the trial database.",
    "Explain: own login only; lock the screen; never share passwords; who to call.",
])

h1("8.2 Someone leaves")
checklist([
    "On their last day: Users &amp; Roles → Edit → untick <b>Account enabled</b>.",
    "Collect any company laptop. If they keep a PC that had the app, or knew the ecl_app "
    "password, change it (4.5).",
    "If they were an administrator: remove them from the DigitalOcean team and GitHub, change the "
    "doadmin password, the DigitalOcean password and the password manager master password, and "
    "appoint a new deputy.",
    "Do not reuse their login for someone else; their sales history stays under their name.",
])

h1("8.3 You and your deputy")
steps([
    "Both have: an Admin login in the app, a DigitalOcean team login with 2FA, GitHub access with "
    "2FA, and the shared password manager folder.",
    "Split the routine: for example you do the monthly backup, your deputy does the quarterly "
    "restore test. Each then knows both jobs.",
    "Fill in the handover sheet (Part 10) together and keep it up to date.",
], bullet=True)

# ---------------------------------------------------------------------------------- Part 9
part("Part 9 · Checklists")

h1("9.1 Every day (2 minutes)")
checklist([
    "The app opens and connects in the morning.",
    "Unlock accounts if asked (after checking it was the person).",
    "Glance at any email from DigitalOcean (alerts, maintenance notices, billing).",
])
h1("9.2 Every week (10 minutes)")
checklist([
    "EOS Dashboard: anything odd in sales, overdue money or expiring stock.",
    "Audit Log: skim for cancelled invoices, voided payments and stock adjustments.",
    "DigitalOcean Insights: disk, CPU, memory look normal.",
])
h1("9.3 Every month (30 minutes)")
checklist([
    "Backup with pgAdmin, encrypted, two places (5.2). Note the date.",
    "Users &amp; Roles: disable leavers, check roles.",
    "DigitalOcean bill: as expected?",
    "Disk usage: how much did it grow this month? (Estimate when 80% will be reached.)",
    "All PCs on the same app version, Windows updated.",
])
h1("9.4 Every 3 months (1 hour)")
checklist([
    "Restore test (5.3). Note the date and result.",
    "Test the internet fallback (hotspot) on one laptop.",
    "Check that both administrators can still sign in to DigitalOcean, GitHub and the password "
    "manager (2FA phones still working).",
])
h1("9.5 Every year")
checklist([
    "Keep one backup as the yearly archive.",
    "Change the ecl_app password (4.5) and the doadmin password, at a quiet time.",
    "Review costs and plan size against growth.",
    "Card expiry, company email and phone numbers on the DigitalOcean account still correct.",
    "Re-read this guide; update the handover sheet.",
])
h1("9.6 Log")
table([["Date", "What (backup / restore test / update / incident)", "Who", "Result"]] +
      [[BLANK, "", "", ""] for _ in range(20)], [25, 85, 25, 35])

# ---------------------------------------------------------------------------------- Part 10
part("Part 10 · Handover sheet")
p("Fill in by hand and keep a printed copy in the office safe. <b>Do not write passwords here</b>; "
  "write where they are kept.")
table([
    ["Item", "Details"],
    ["Administrator 1 (name, phone)", BLANK],
    ["Administrator 2 / deputy (name, phone)", BLANK],
    ["Password manager used, and who can open the shared folder", BLANK],
    ["Where the 2FA recovery codes are kept", BLANK],
    ["DigitalOcean account email", BLANK],
    ["Database cluster name and region", BLANK],
    ["Pool name and port", "ecl_pool, 25061"],
    ["Maintenance window (UTC and Myanmar time)", BLANK],
    ["GitHub repository", BLANK],
    ["Where the monthly backups are kept (both places)", BLANK],
    ["Date of the last restore test", BLANK],
    ["Company card used for billing, and its expiry month", BLANK],
    ["Internet provider and support phone number", BLANK],
    ["Hotspot phone and who holds it", BLANK],
    ["Current app version on all PCs", BLANK],
    ["Developer / IT contact for help", BLANK],
], [75, 95])

# ---------------------------------------------------------------------------------- Part 11
part("Part 11 · Words and sources")

h1("11.1 Words used in this guide")
table([
    ["Word", "Meaning"],
    ["Cluster", "Your database server at DigitalOcean (one or more nodes)."],
    ["Node", "One server. A standby node is a spare that takes over if the main one fails."],
    ["Managed database", "A database where the provider looks after the server, updates and backups."],
    ["Connection", "An open line between one app window and the database. The plan limits how "
                   "many can be open at once."],
    ["Connection pool", "A gatekeeper that lets many app windows share a few real connections."],
    ["doadmin / owner connection", "The all-powerful database login. For setup, upgrades and "
                                   "backups only."],
    ["ecl_app", "The restricted database login used by staff PCs."],
    ["TLS / SSL", "Encryption of the connection, like the padlock in a web browser."],
    ["2FA", "Two-factor sign-in: password plus a code from your phone."],
    ["Trusted sources", "A list of internet addresses allowed to reach the database."],
    ["Static IP address", "An internet address for the office that never changes."],
    ["VPN", "A private tunnel over the internet, e.g. Tailscale."],
    ["Point-in-time recovery", "Restoring the database as it was at a chosen minute."],
    ["pgAdmin", "A free program to look at, back up and restore PostgreSQL databases."],
    ["BitLocker / FileVault", "Disk encryption built into Windows / macOS."],
    ["UTC", "World standard time. Myanmar time is UTC+6:30."],
], [45, 125])

h1("11.2 Sources")
p("DigitalOcean facts in this guide (prices, connection limits, pools, backups) were checked in "
  "December 2026 against:")
steps([
    "DigitalOcean documentation, PostgreSQL limits: docs.digitalocean.com/products/databases/"
    "postgresql/details/limits/",
    "DigitalOcean documentation, connection pools: docs.digitalocean.com/products/databases/"
    "postgresql/how-to/manage-connection-pools/",
    "DigitalOcean managed PostgreSQL pricing guides: infratally.com, cloudcompare.dev, "
    "itechguides.com",
], bullet=True)
p("DigitalOcean changes its screens from time to time. If a button has moved, its documentation "
  "search usually finds the new place quickly.")

build(OUT, "Inventory & Orders - Deployment Guide", "Inventory & Orders · Deployment Guide · private")
