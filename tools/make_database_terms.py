"""Build docs/Database-Terms-Explained.pdf: managed-database words in plain English, for the owner.

    python tools/make_database_terms.py [docs/Database-Terms-Explained.pdf]
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guide_pdf import (
    DARK,
    GREEN,
    GREY,
    ROOT,
    W,
    box,
    build,
    cover,
    h1,
    h2,
    note,
    p,
    part,
    steps,
    story,
    table,
    tip,
)

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "Database-Terms-Explained.pdf")
TW = [38, 72, 60]                       # term / what it means / what you do with it


def terms(rows):
    table([["Term", "What it means", "What you use it for"]] + rows, TW)


def picture():
    """Your PCs -> internet -> provider's building: pool -> database -> backups."""
    d = Drawing(W, 70 * mm)
    light, pale = colors.HexColor("#EAF5EE"), colors.HexColor("#F4F7F5")

    def node(x, y, w, h, title, sub, fill):
        d.add(Rect(x, y, w, h, rx=6, ry=6, fillColor=fill, strokeColor=GREEN, strokeWidth=1))
        d.add(String(x + w / 2, y + h - 15, title, textAnchor="middle", fontName="Helvetica-Bold",
                     fontSize=9, fillColor=DARK))
        for i, line in enumerate(sub):
            d.add(String(x + w / 2, y + h - 28 - 11 * i, line, textAnchor="middle",
                         fontName="Helvetica", fontSize=7.5, fillColor=GREY))

    def arrow(x1, y, x2, label):
        d.add(Line(x1, y, x2 - 6, y, strokeColor=GREEN, strokeWidth=1.4))
        d.add(Polygon([x2, y, x2 - 7, y + 3.5, x2 - 7, y - 3.5], fillColor=GREEN, strokeColor=GREEN))
        d.add(String((x1 + x2) / 2, y + 6, label, textAnchor="middle", fontName="Helvetica",
                     fontSize=7, fillColor=GREY))

    # the provider's "building"
    d.add(Rect(170, 2, W - 172, 192, rx=8, ry=8, fillColor=None, strokeColor=GREY,
               strokeWidth=0.8, strokeDashArray=[4, 3]))
    d.add(String(176, 184, "The provider (DigitalOcean / Neon) - the 'cluster' or 'project'",
                 fontName="Helvetica-Bold", fontSize=7.5, fillColor=GREY))
    y, h = 95, 72
    node(0, y, 105, h, "Your PCs", ["the app on each PC", "uses the connection", "details"], pale)
    node(185, y, 95, h, "Connection pool", ["a receptionist:", "shares a few lines", "among many PCs"], light)
    node(305, y, 170, h, "Database server (node)", ["PostgreSQL runs here", "holds the database", "ecl_inventory"], light)
    arrow(105, y + h / 2, 185, "internet, SSL")
    arrow(280, y + h / 2, 305, "")
    node(305, 10, 170, 55, "Backups", ["automatic daily copies", "+ point-in-time restore"], pale)
    d.add(Line(390, 65, 390, y, strokeColor=GREEN, strokeWidth=1, strokeDashArray=[3, 2]))
    node(185, 10, 95, 55, "Trusted sources", ["the guest list:", "who may connect"], pale)
    story.extend([d, Spacer(1, 4 * mm)])


# --------------------------------------------------------------------------------------------
cover("Database Terms Explained", "The words you will meet on DigitalOcean, Neon and pgAdmin, in plain "
      "English, and what each one is for", "For the administrators · no technical knowledge needed")

part("Part 1 · The big picture")
h1("1.1 What a managed database is")
p("The app does not keep its data on any one PC. Every PC reads and writes the same data in one "
  "<b>database</b> that lives on a computer in a data centre. A <b>managed database</b> means a "
  "company (DigitalOcean, Neon) runs that computer for you: they keep it switched on, install "
  "security fixes, take backups and replace broken hardware. You rent it by the month and only "
  "choose a few settings.")
p("A useful comparison: the database is a <b>filing cabinet</b>, the managed service is a "
  "<b>secure storage building</b> that looks after the cabinet. You decide who gets a key, how big "
  "the cabinet is, and you check the building's copies of your files are being made. You do not "
  "have to fix the lock or the roof.")
picture()
h1("1.2 What you are responsible for, and what they are")
table([
    ["The provider looks after", "You look after"],
    ["The computer, power, cooling, disks, network", "Who has the passwords (keys) and where they are kept"],
    ["Installing PostgreSQL and its security fixes", "Which internet addresses may connect (trusted sources)"],
    ["Automatic daily backups for a few days", "Your own monthly backup and testing that a restore works"],
    ["Replacing failed hardware", "Choosing the plan size and adding disk space when it fills"],
    ["Keeping your data encrypted on their disks", "Paying the bill (an unpaid bill can mean deletion)"],
], [85, 85])
h1("1.3 How to use this document")
steps([
    "Part 2 explains the basic words (database, table, row...). Read it once.",
    "Part 3 explains connecting: the details every PC needs. You will use this most.",
    "Parts 4 and 5 walk through DigitalOcean and Neon screen by screen: what each setting means, "
    "what we chose, and whether you ever need to touch it.",
    "Parts 6 to 8 cover security, backups and performance words.",
    "Part 9 is a traffic-light list of settings: safe, careful, dangerous.",
    "Part 10 is an A-Z index to look a word up quickly.",
], bullet=True)
tip("In the PDF you can search (Ctrl+F on Windows, Cmd+F on Mac) for any word you see on screen.")

# --------------------------------------------------------------------------------------------
part("Part 2 · Database basics")
h1("2.1 The building blocks")
terms([
    ["Database", "An organised store of data that many people can use at once, safely.",
     "Ours is called <b>ecl_inventory</b>. Everything the app knows is in it."],
    ["PostgreSQL (Postgres)", "The free, very widely used database software our app talks to. "
     "DigitalOcean and Neon both run it for you.", "Nothing to do. When asked for a 'database "
     "engine', choose PostgreSQL."],
    ["Version (e.g. 16, 17)", "The PostgreSQL release. Each major version is supported for about "
     "5 years.", "Pick the newest offered when creating. Upgrade every few years (Deployment Guide 7.4)."],
    ["Table", "Like one Excel sheet: one kind of thing, e.g. <i>customers</i>, <i>invoices</i>.",
     "You will see them in pgAdmin and in the database diagram. 24 tables in our app."],
    ["Row (record)", "One line in a table: one customer, one invoice.", "-"],
    ["Column (field)", "One kind of detail in a table: <i>name</i>, <i>phone</i>, <i>total</i>.", "-"],
    ["Primary key (PK, id)", "A unique number that identifies each row, like a customer number.",
     "Never change these by hand."],
    ["Foreign key (FK)", "A column that points to a row in another table, e.g. an invoice's "
     "<i>customer_id</i>.", "This is how invoices 'know' their customer."],
    ["Schema", "Two meanings: (1) the structure of the tables and columns; (2) a folder inside a "
     "database (ours uses the default one called <i>public</i>).",
     "In pgAdmin you open Schemas → public → Tables."],
    ["Schema version", "Our app's own number for the table structure (now 5).",
     "Decides whether 'Database upgrade needed' appears."],
    ["SQL", "The language used to ask a database questions or change it.",
     "The app writes all SQL for you. You never need to type any."],
    ["Query", "One question or instruction to the database, e.g. 'list unpaid invoices'.",
     "Seen in 'slow query' or 'query statistics' screens."],
    ["Transaction", "A group of changes that happen all together or not at all (an invoice and "
     "its stock movement are saved together).", "Protects you from half-saved data if the "
     "internet drops."],
    ["Index", "A lookup list that makes searching a table fast, like the index of a book.",
     "The app creates them. Nothing to do."],
])

h1("2.2 Server words")
terms([
    ["Cluster", "DigitalOcean's word for your database server (one or more computers working as one).",
     "You create one cluster. It holds both your live and trial databases."],
    ["Node", "One computer in the cluster. The Basic plan has one node.",
     "More nodes = a spare one ready if the first fails (standby node)."],
    ["Primary node", "The node that accepts changes.", "Your PCs always talk to this one."],
    ["Standby node", "A copy kept up to date that takes over automatically if the primary fails.",
     "Optional, roughly doubles the price. Consider it later (6.4 of the Deployment Guide)."],
    ["Read-only node (replica)", "A copy that can only be read from, used to spread heavy reporting.",
     "Not needed at your size."],
    ["Instance / server / host", "Different words for 'the computer the database runs on'.", "-"],
    ["Region / datacenter", "The city where the computer is (e.g. Singapore SGP1).",
     "Choose the one closest to Myanmar: Singapore. Cannot be changed later without moving."],
    ["Droplet", "DigitalOcean's ordinary rented computer (not a managed database).",
     "You do not need any Droplets. Do not confuse the two menus."],
    ["Project (DigitalOcean)", "A folder grouping your DigitalOcean resources.", "Keep the database in one project, e.g. 'EOS'."],
    ["Uptime / downtime", "Time the database is reachable / not reachable.",
     "Single-node plans can have a few minutes of downtime during repairs or maintenance."],
])

# --------------------------------------------------------------------------------------------
part("Part 3 · Connecting: the details every PC needs")
h1("3.1 Connection details")
p("To reach the database, a program needs six pieces of information, like an address, a door "
  "number and a key. Providers show them in a box called <b>Connection details</b> (DigitalOcean) or "
  "<b>Connect</b> (Neon). The app's <b>Database connection settings…</b> window asks for exactly these.")
terms([
    ["Host (hostname)", "The internet address of the database server, e.g. "
     "<i>db-postgresql-sgp1-12345-do-user-678.k.db.ondigitalocean.com</i>.",
     "Typed into 'Server host'. Changes if you restore into a new cluster."],
    ["Port", "The 'door number' on that server. Different doors lead to different services.",
     "DigitalOcean: <b>25060</b> direct (owner), <b>25061</b> pool (staff). Neon: 5432."],
    ["Database (name)", "Which database on the server.", "<b>ecl_inventory</b> (or the pool name "
     "<b>ecl_pool</b> on staff PCs)."],
    ["User (username, role, login)", "Who is connecting. Database users are not the same as the "
     "app's staff logins.", "<b>doadmin</b> = owner (you only). <b>ecl_app</b> = staff PCs."],
    ["Password", "The database user's password, usually long and random.",
     "Kept in your password manager. Different from staff sign-in passwords."],
    ["SSL mode (sslmode)", "Whether the connection is encrypted. <i>require</i> = always encrypted.",
     "Always <b>require</b> for a cloud database."],
])
h1("3.2 The connection string, piece by piece")
p("A <b>connection string</b> (also <i>connection URI</i> or <i>URL</i>) is all six details "
  "written as one line. You copy it from the provider and paste it where asked (for example the "
  "<b>Upgrade now</b> window).")
box('<font face="Courier" size="8">postgresql://<b>doadmin</b>:<b>AVNS_secret</b>@<b>db-pg-sgp1-123.'
    'k.db.ondigitalocean.com</b>:<b>25060</b>/<b>ecl_inventory</b>?<b>sslmode=require</b></font>')
table([
    ["Part", "Meaning"],
    ["postgresql://", "The kind of database (PostgreSQL)."],
    ["doadmin", "User."],
    [": AVNS_secret", "Password (between the colon and the @). This is why the string is secret."],
    ["@db-pg-sgp1-123...com", "Host."],
    [":25060", "Port."],
    ["/ecl_inventory", "Database name."],
    ["?sslmode=require", "Options: here, 'always encrypt'. Neon adds <i>&amp;channel_binding=require</i>, "
     "an extra check; leave it in."],
], [45, 125])
note("A connection string contains the password. Treat it like a bank PIN: password manager only, "
     "never email, chat, screenshots or sticky notes.")
h1("3.3 The two kinds of connection you have")
table([
    ["", "Owner connection", "Staff (app) connection"],
    ["User", "doadmin (DigitalOcean) / neondb_owner (Neon)", "ecl_app"],
    ["Can do", "Everything, including deleting all data and changing the structure",
     "Only what the app needs; cannot delete history or change the structure"],
    ["Used for", "Setup, upgrades, backups, emergencies", "Every day, on every PC"],
    ["Where it lives", "Password manager of the two administrators", "Saved in the app on each PC"],
    ["Port / database (DigitalOcean)", "25060 / ecl_inventory", "25061 / ecl_pool"],
], [38, 66, 66])
h1("3.4 Other connection words")
terms([
    ["Public network", "Reaching the database over the ordinary internet.",
     "What your PCs use (office and outside)."],
    ["Private network / VPC", "A private network inside the provider, only for their other "
     "computers (Droplets).", "Not used by you; your PCs are not inside DigitalOcean. Ignore 'VPC'."],
    ["Connection", "One open 'phone line' between a program and the database.",
     "Each PC uses a few. The Basic plan allows about 22 at once."],
    ["Connection limit", "The most connections the server accepts at the same time.",
     "Why we use a pool: 30 PCs could otherwise run out."],
    ["Connection pool", "A 'receptionist' that shares a small number of real connections among "
     "many PCs (DigitalOcean uses software called PgBouncer).", "Staff PCs connect to the pool "
     "<b>ecl_pool</b>, never directly."],
    ["Pool mode: Transaction", "A real connection is lent to a PC only while it saves or reads "
     "something, then returned.", "<b>Use this.</b> The app is built for it."],
    ["Pool mode: Session / Statement", "Session: a PC keeps its connection until it disconnects. "
     "Statement: lent per single command.", "Do not use."],
    ["Pool size", "How many real connections the pool may use.", "<b>15</b> on the Basic plan."],
    ["Pooled connection (Neon)", "Neon's built-in pool: same host with <i>-pooler</i> added.",
     "For staff PCs on Neon. Owner/upgrades use the host without -pooler."],
    ["Timeout", "How long a program waits before giving up.", "The app gives up after 10 seconds "
     "and shows 'Cannot reach the database'."],
    ["Latency", "The delay for a message to travel to the server and back.",
     "Singapore is close to Myanmar, so screens feel quick."],
])

# --------------------------------------------------------------------------------------------
part("Part 4 · DigitalOcean, screen by screen")
p("Log in at <b>cloud.digitalocean.com</b> → left menu <b>Databases</b> → click your cluster. Tabs "
  "along the top lead to the screens below. DigitalOcean renames things now and then; if a name "
  "differs slightly, look for the closest match.")
h1("4.1 Creating the cluster")
terms([
    ["Database engine", "Which database software.", "<b>PostgreSQL</b>, newest version."],
    ["Datacenter region", "City of the server.", "<b>Singapore</b>."],
    ["Database configuration / plan", "How big the server is: vCPU, RAM (memory), storage.",
     "<b>Basic</b>, 1 vCPU, 1 GiB RAM, 10 GiB storage (about US$15/month)."],
    ["vCPU", "Share of a processor: how much work it can do at once.", "1 is enough to start."],
    ["RAM / memory (GiB)", "Fast working memory. More RAM = more data kept ready = faster.",
     "1 GiB to start; 2 GiB if it feels slow (Deployment Guide 6.5)."],
    ["Storage / disk (GiB)", "Space for the data itself.", "10 GiB lasts years for normal records."],
    ["Shared vs dedicated CPU", "Shared: the processor is shared with other customers (cheaper). "
     "Dedicated: yours alone.", "Shared (Basic) is fine for 10-30 PCs."],
    ["Standby nodes", "Spare copies for automatic take-over.", "<b>0</b> to start."],
    ["Cluster name", "A label only you see.", "e.g. <i>eos-db</i>."],
    ["Tags", "Optional labels for organising.", "Not needed."],
])
h1("4.2 Overview")
terms([
    ["Connection details", "The host, port, user, password and string (Part 3). Has dropdowns for "
     "network, database/pool and user.", "Copy the owner string or staff details from here."],
    ["Public network / VPC network", "Which address to show (see 3.4).", "Choose <b>Public network</b>."],
    ["Connection parameters / Connection string / Flags", "Same details in different layouts.",
     "Parameters = separate fields (for the app's window). String = one line (for Upgrade now)."],
    ["Download CA certificate", "A file proving the server is really DigitalOcean's.",
     "Only needed for the stricter SSL mode <i>verify-full</i>. Not needed with <i>require</i>."],
    ["Status (Online / Creating / Resizing / Migrating)", "What the cluster is doing now.",
     "Should say <b>Online</b>."],
])
h1("4.3 Insights (metrics) and Logs")
terms([
    ["Metrics / Insights", "Graphs of how busy the server is over time.", "Glance once a month."],
    ["CPU usage", "How hard the processor works.", "Often above 80% = consider resizing."],
    ["Memory usage", "How much RAM is used.", "Normally high; a database uses spare memory to be fast."],
    ["Disk usage", "How full the storage is.", "Act at 80%: add storage (it cannot be removed later)."],
    ["Connections", "How many connections are open.", "Should stay well under 22 with the pool."],
    ["Load average", "How many tasks are waiting for the CPU.", "Watch together with CPU."],
    ["Throughput / IOPS", "How much data is read and written per second.", "Information only."],
    ["Logs", "The server's diary of events and errors.", "Useful to send to a developer if something breaks."],
    ["Slow queries / Query statistics", "Questions that took a long time.", "For a developer; ignore otherwise."],
    ["Alerts / alert policy", "An email when a metric crosses a line (e.g. disk over 80%).",
     "Set up the four alerts in Deployment Guide 6.6."],
])
h1("4.4 Users & Databases")
terms([
    ["Users", "Database logins (not app staff).", "<b>doadmin</b> (comes with the cluster) and "
     "<b>ecl_app</b> (you create it)."],
    ["doadmin", "DigitalOcean's built-in owner login with full rights.", "Setup, upgrades, backups."],
    ["Add new user", "Creates a database login.", "Used once to create <b>ecl_app</b>."],
    ["Reset password", "Gives a user a new random password; the old one stops working at once.",
     "After a lost laptop or a leaver (Deployment Guide 4.5). Then update every PC."],
    ["Password encryption (scram / md5)", "How the password is checked. scram is newer and safer.",
     "Leave the default."],
    ["Databases", "The databases inside the cluster.", "<b>ecl_inventory</b> (live), optional "
     "<b>ecl_trial</b>. <i>defaultdb</i> comes with the cluster; leave it empty."],
    ["Add new database", "Creates an empty database.", "Used once per database at setup."],
])
h1("4.5 Connection Pools")
terms([
    ["Create a connection pool", "Adds a pool (3.4).", "Name <b>ecl_pool</b>, database "
     "ecl_inventory, user ecl_app, mode Transaction, size 15."],
    ["Pool name", "Becomes the 'database' name staff PCs type.", "ecl_pool."],
    ["Inbound user", "Which login the PCs use through the pool. 'Use inbound user' passes the PC's "
     "own login through.", "ecl_app (either way works)."],
    ["Pool size / available connections", "Real connections used by the pool / left over.",
     "Leave a few spare for you and DigitalOcean."],
    ["Edit / Delete pool", "Change mode or size / remove it.", "Deleting stops every PC at once."],
])
h1("4.6 Backups")
terms([
    ["Automatic backups", "Daily copies taken by DigitalOcean, kept for 7 days. Included in the price.",
     "Nothing to switch on; check it lists recent ones."],
    ["Point-in-time recovery (PITR)", "Restore to any minute within the last 7 days, not just once a day.",
     "E.g. 'go back to 10:15 this morning, before the mistake'."],
    ["Restore from backup", "Creates a <b>new cluster</b> with the old data. The original is untouched.",
     "Then point PCs to the new host (it has a new host name)."],
    ["Fork", "Same as a restore but for making a copy to test with.", "For restore tests."],
    ["Retention", "How long backups are kept.", "7 days here; your own monthly copies keep longer history."],
])
h1("4.7 Settings")
terms([
    ["Trusted sources (also the Network Access tab)", "The guest list: only listed addresses may "
     "connect. Empty list = anyone on the internet may <i>try</i> (password still needed).",
     "You chose open + password for flexibility. Later you can list the office address (4.8 of "
     "the Deployment Guide)."],
    ["Maintenance window", "A weekly time slot when DigitalOcean may install updates; can cause a "
     "short interruption.", "Choose a quiet time, e.g. Sunday 03:00 Myanmar time."],
    ["Upgrade (PostgreSQL version)", "Moves to a newer major version.", "Every few years, after a backup."],
    ["Cluster configuration / Resize", "Change plan size or add storage.", "Up any time. Storage "
     "cannot go down again."],
    ["Storage autoscaling", "Adds disk space automatically when it reaches a threshold "
     "(extra cost per added step).", "Optional safety net; email alerts plus manual adding is enough."],
    ["Advanced configuration", "Fine-tuning of PostgreSQL itself (timezone, memory settings...).",
     "<b>Leave alone.</b>"],
    ["Project", "Move the cluster to another DigitalOcean project folder.", "-"],
    ["Destroy / Delete cluster", "Permanently deletes the server, its data and its backups.",
     "<b>Never</b>, unless you have your own backup and really mean it."],
])
h1("4.8 Account-level words")
terms([
    ["Team", "Your DigitalOcean account can have several members with their own logins.",
     "Add your deputy as a member, do not share your login."],
    ["Two-factor authentication (2FA)", "A second check (code on your phone) at login.",
     "<b>Turn on</b> for every member."],
    ["API token", "A password that lets programs control your account.", "You do not need any. "
     "Delete any you did not create."],
    ["Billing / invoice / payment method", "Monthly charges, by card or PayPal.",
     "Set a billing alert (e.g. over US$25)."],
    ["Credits", "Prepaid or promotional balance.", "Used before your card is charged."],
])

# --------------------------------------------------------------------------------------------
part("Part 5 · Neon, screen by screen")
p("Neon is another provider of managed PostgreSQL, good for trying things out. It uses different "
  "words for some of the same ideas. Log in at <b>console.neon.tech</b>.")
h1("5.1 Neon's own words")
terms([
    ["Organization", "Your Neon account space (can include team members).", "-"],
    ["Project", "Neon's equivalent of a cluster: your databases, roles and settings.",
     "One project for the trial."],
    ["Branch", "A copy of the whole database at a moment in time, made instantly. The main one is "
     "called <b>production</b> (or <i>main</i>).", "Always use production. A branch is a cheap "
     "way to test a change on a copy."],
    ["Compute / endpoint", "The engine that runs your database queries. Can sleep when unused.", "-"],
    ["Compute unit (CU)", "Size of the compute: 1 CU is about 4 GB RAM. Small trials use 0.25 CU.",
     "The default is fine for a trial."],
    ["Autoscaling", "The compute grows and shrinks with demand between a minimum and maximum.",
     "Leave the default."],
    ["Scale to zero (formerly auto-suspend)", "After about 5 minutes with no use the compute "
     "sleeps; the next connection wakes it in about a second.", "Why the first sign-in of the day "
     "can be a little slower. Fixed on the Free plan."],
    ["CU-hours", "Compute size × hours it ran. The Free plan includes 100 CU-hours per project "
     "per month.", "Scale to zero keeps usage low."],
    ["Storage", "Space for your data. The Free plan allows about 1 GB per project.",
     "Enough for a trial; not for years of real data."],
    ["Role", "Neon's word for a database user. <b>neondb_owner</b> is created with the project.",
     "neondb_owner = owner connection; ecl_app = staff."],
    ["neondb", "The database created with the project.", "Use it, or create <b>ecl_inventory</b>."],
    ["Connect (button)", "Shows the connection string for a branch, database and role.",
     "Switch <b>Connection pooling</b> off for the owner string, on for staff PCs."],
    ["-pooler", "Added to the host name when pooling is on.", "Staff PCs: with. Upgrades: without."],
    ["Restore window / history window", "How far back you can restore (Free: 6 hours; paid: up "
     "to 7 or 30 days).", "Free plan is not a real backup: keep your own copies."],
    ["Instant restore / Time Travel", "Restore or look at data as it was at a past moment within "
     "the window.", "For undoing a mistake quickly."],
    ["IP allow", "Neon's trusted sources (paid plans).", "-"],
])
tip("Neon is fine for trying the app. For the real company data the Deployment Guide uses "
    "DigitalOcean, which keeps 7 days of backups on the cheapest plan and never sleeps.")

# --------------------------------------------------------------------------------------------
part("Part 6 · Security words")
terms([
    ["Encryption in transit (SSL / TLS)", "Data is scrambled while it travels over the internet, "
     "so nobody in between can read it.", "Guaranteed by sslmode=require."],
    ["Encryption at rest", "Data is scrambled on the provider's disks.", "Done by the provider automatically."],
    ["Disk encryption on PCs (BitLocker / FileVault)", "Scrambles the PC's own disk, so a stolen "
     "laptop does not give away the saved connection.", "Turn on for every PC (Deployment Guide 4.3)."],
    ["Credentials", "Any username + password, key or token.", "Password manager only."],
    ["Least privilege", "Give each login only the rights it needs.", "Why staff PCs use ecl_app, not doadmin."],
    ["Privileges / grants / permissions", "The list of what a database user may do.",
     "Set by the setup command. Never change by hand."],
    ["Superuser / owner", "A login allowed to do anything.", "doadmin / neondb_owner."],
    ["Append-only", "Rows can be added but never changed or deleted.",
     "Our audit log and stock movements are append-only for ecl_app."],
    ["Trusted sources / IP allowlist / firewall", "Only listed internet addresses may connect.",
     "Optional now; strongest single extra protection."],
    ["IP address / static IP", "The internet address of your office connection. 'Static' = it "
     "never changes.", "Needed before you can use trusted sources usefully."],
    ["VPN", "A private tunnel so outside PCs appear to come from the office.",
     "A later option with a static IP."],
    ["Brute force", "Guessing passwords by trying millions of them.", "Long random database "
     "passwords make this hopeless; the app locks staff after 5 wrong tries."],
    ["Phishing", "Fake emails or pages that trick you into giving a password.",
     "Always type cloud.digitalocean.com yourself; never log in from an email link."],
    ["Rotate a password", "Replace it with a new one on purpose.", "After someone leaves or a PC is lost."],
    ["Audit log", "A record of who did what.", "Admin → Audit log in the app; DigitalOcean also "
     "has an account security history."],
])

# --------------------------------------------------------------------------------------------
part("Part 7 · Backup and recovery words")
terms([
    ["Backup", "A copy of the data from which you can rebuild it.", "Provider's daily + your monthly."],
    ["Restore", "Rebuilding a database from a backup.", "Test every 3 months (Deployment Guide 5.3)."],
    ["Snapshot", "A backup of everything at one instant.", "Same idea as a daily backup."],
    ["Point-in-time recovery (PITR)", "Restore to a chosen minute, using the daily backup plus the "
     "log of every change since.", "Undo a mistake made today."],
    ["WAL (write-ahead log)", "PostgreSQL's diary of every change, used for PITR.", "Information only."],
    ["Retention", "How long backups are kept before being deleted.", "7 days (DigitalOcean Basic)."],
    ["pg_dump / dump file", "The standard way to export a PostgreSQL database to one file.",
     "pgAdmin's Backup… uses it."],
    ["Custom format (.backup)", "pg_dump's compressed format, restorable only with PostgreSQL tools.",
     "Choose it in pgAdmin."],
    ["pgAdmin", "A free program to look inside a PostgreSQL database, back it up and restore it.",
     "Installed on the administrators' PCs only."],
    ["Off-site copy", "A backup stored somewhere other than the provider.",
     "Your monthly file, encrypted, kept in two places."],
    ["RPO (recovery point objective)", "How much recent work you could lose. With PITR: minutes.", "-"],
    ["RTO (recovery time objective)", "How long it takes to be working again after a disaster.",
     "Typically 1-2 hours for a restore plus updating the PCs."],
    ["Disaster recovery", "The plan for getting back after something serious.",
     "The table in Deployment Guide 5.4."],
    ["Export", "Saving data in another format (CSV, Excel).", "Not a backup: it cannot rebuild the "
     "database, but you can read it."],
])

# --------------------------------------------------------------------------------------------
part("Part 8 · Performance, size and cost words")
terms([
    ["Plan / tier / size", "The fixed amount of CPU, memory and storage you pay for.", "Basic 1 GiB."],
    ["Scale up / resize", "Move to a bigger plan.", "A few clicks; a short interruption."],
    ["Scale down", "Move to a smaller plan.", "Possible for CPU/memory, not for storage."],
    ["Additional storage", "Extra disk bought in steps.", "About US$2 per 10 GiB per month."],
    ["Bandwidth / egress / transfer", "Data sent out of the provider over the internet.",
     "Small for our app; included."],
    ["Throughput", "Amount of work per second.", "-"],
    ["Bottleneck", "The one part that limits speed (CPU, memory, disk or internet).",
     "Usually the office internet, not the database."],
    ["Cache", "Recently used data kept in memory for speed.", "Why memory usage looks high: normal."],
    ["Vacuum / autovacuum", "PostgreSQL's automatic tidying of old row versions.", "Automatic. Nothing to do."],
    ["Monthly cost / hourly billing", "Charged per hour, capped at the monthly price.",
     "Deleting a test cluster stops its cost."],
    ["High availability (HA)", "Staying online when hardware fails, using standby nodes.",
     "Not on the single-node Basic plan."],
    ["SLA", "The provider's promise of availability (e.g. 99.95%) and refund if missed.",
     "Applies mainly to plans with a standby node."],
])

# --------------------------------------------------------------------------------------------
part("Part 9 · Safe, careful, dangerous")
p("A quick guide to what you can click without worry.")
table([
    ["", "Settings and actions"],
    ["<font color='#01713E'><b>SAFE</b></font><br/>look any time",
     "Overview, Insights / metrics, Logs, Backups list, Connection details (show / copy), billing "
     "page, alerts, Neon Monitoring."],
    ["<font color='#B07A00'><b>CAREFUL</b></font><br/>plan it, quiet time, tell staff",
     "Resize / add storage, maintenance window, Reset password (every PC must be updated), new "
     "connection pool or pool changes, trusted sources (a wrong list locks everyone out), "
     "PostgreSQL version upgrade, Upgrade now in the app, restore (creates a new cluster)."],
    ["<font color='#B00020'><b>DANGEROUS</b></font><br/>almost never",
     "Destroy / delete cluster, delete database, delete user ecl_app or doadmin, delete the pool, "
     "Advanced configuration, deleting a Neon project or the production branch, sharing the owner "
     "connection, creating API tokens."],
], [35, 135])
note("Before anything in CAREFUL or DANGEROUS: take your own backup first (Deployment Guide 5.2).")

# --------------------------------------------------------------------------------------------
part("Part 10 · A-Z index")
index = [
    ("Advanced configuration", "4.7"), ("Alert", "4.3"), ("Append-only", "6"), ("Audit log", "6"),
    ("Autoscaling (Neon)", "5.1"), ("Backup", "7"), ("Bandwidth", "8"), ("Branch", "5.1"),
    ("CA certificate", "4.2"), ("Cache", "8"), ("Cluster", "2.2"), ("Column", "2.1"),
    ("Compute / CU", "5.1"), ("Connection", "3.4"), ("Connection pool", "3.4, 4.5"),
    ("Connection string", "3.2"), ("Credentials", "6"), ("Database", "2.1"), ("defaultdb", "4.4"),
    ("Destroy cluster", "4.7, 9"), ("doadmin", "3.3, 4.4"), ("Droplet", "2.2"),
    ("ecl_app", "3.3"), ("ecl_inventory", "2.1"), ("ecl_pool", "4.5"), ("Encryption", "6"),
    ("Export", "7"), ("Foreign key", "2.1"), ("Fork", "4.6"), ("High availability", "8"),
    ("Host", "3.1"), ("Index", "2.1"), ("IP address", "6"), ("Latency", "3.4"),
    ("Maintenance window", "4.7"), ("Metrics", "4.3"), ("neondb_owner", "5.1"), ("Node", "2.2"),
    ("pg_dump", "7"), ("pgAdmin", "7"), ("PITR", "4.6, 7"), ("Pool mode", "3.4"), ("Pool size", "3.4"),
    ("Port", "3.1"), ("PostgreSQL", "2.1"), ("Primary key", "2.1"), ("Privileges", "6"),
    ("Project", "2.2, 5.1"), ("Query", "2.1"), ("Region", "2.2"), ("Reset password", "4.4"),
    ("Resize", "4.7, 8"), ("Restore", "4.6, 7"), ("Restore window (Neon)", "5.1"), ("Retention", "7"),
    ("Role", "5.1"), ("Row", "2.1"), ("RPO / RTO", "7"), ("Scale to zero", "5.1"), ("Schema", "2.1"),
    ("Schema version", "2.1"), ("SLA", "8"), ("SQL", "2.1"), ("SSL / sslmode", "3.1, 6"),
    ("Standby node", "2.2"), ("Storage", "4.1"), ("Storage autoscaling", "4.7"), ("Table", "2.1"),
    ("Timeout", "3.4"), ("Transaction", "2.1"), ("Trusted sources", "4.7, 6"), ("Two-factor authentication (2FA)", "4.8"),
    ("User", "3.1"), ("vCPU", "4.1"), ("Version", "2.1"), ("VPC", "3.4"), ("VPN", "6"), ("WAL", "7"),
]
index = sorted(index, key=lambda e: e[0].lower())
PER_PAGE = 33                      # rows per page; each page reads down the left, then the right
for start in range(0, len(index), 2 * PER_PAGE):
    chunk = index[start:start + 2 * PER_PAGE]
    half = (len(chunk) + 1) // 2
    rows = [["Word", "Section", "Word", "Section"]]
    for i in range(half):
        a = chunk[i]
        b = chunk[i + half] if i + half < len(chunk) else ("", "")
        rows.append([a[0], a[1], b[0], b[1]])
    table(rows, [55, 30, 55, 30])
h2("Sources")
p("DigitalOcean product documentation (PostgreSQL how-tos, limits, connection pools, resize and "
  "storage autoscaling, securing clusters) and Neon documentation (plans, scale to zero, history / "
  "restore window), checked December 2026. Screens and limits change; the provider's own page wins "
  "if it differs.", )

build(OUT, "Database Terms Explained", "Inventory & Orders · Database Terms Explained · private")
