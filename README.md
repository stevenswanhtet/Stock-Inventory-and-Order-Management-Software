# Eucalyptus Co.Ltd: Stock Inventory & Order Management

A desktop application (Windows, with a Mac build) for a pharmaceutical distributor. Every user works on one shared, live PostgreSQL database. Each user has a role, and the role decides which screens and actions they can use.

* **Batch and expiry tracking.** Stock is held per product, batch and warehouse. Orders take the batch that expires first (first-expiry-first-out); warehouse staff can choose other batches when picking. Expired stock is never sold.
* **Several warehouses**, with transfers between them. Set up for North Dagon Main (the **official**, registered warehouse), North Dagon Minor 1 and 2, Pathein and Mandalay. The official warehouse is listed first and is the default for new orders and purchase orders. There is always exactly one, and it cannot be made inactive.
* **Departments:** every order and invoice belongs to a department (**Ri and Co** or **Eucalyptus**) for reporting. Invoices are always issued by **EOS Distribution**; the department is not printed.
* **Sales by salesperson:** every sale is credited to a salesperson. Sales staff see only their own figures; Managers and Admins see everyone's.
* **Purchasing:** suppliers, purchase orders, approval, and goods receiving that records the batch number and expiry date.
* **Customer orders:** Draft → Approved (stock reserved) → Picked → Dispatched → Invoiced.
* **New invoice form:** fill in customer, products and quantities, and the invoice is issued in one step. Stock is deducted first-expiry-first-out; if there is not enough stock, nothing is saved.
* **Invoice PDFs** with your logo, batch and expiry on every line, commercial tax, the amount in words, bank details and signature blocks.
* **Payment tracking:** Unpaid, Partly Paid, Paid or Overdue, plus an aged-receivables report. Managers can void a payment or cancel an invoice entered by mistake; both stay on record.
* **EOS Dashboard app** (Managers and Admins): a separate, read-only app with all the charts; the main app has none. It uses the same live database and logins, and nothing in it can change records.
  * **Overview:** sales trend by department, sales by salesperson, top products and customers, money owed by age, stock by warehouse, and action items.
  * **Drill-down tabs** for **Salespeople, Products, Customers, Departments and Warehouses.** Each lists every entry with sales, change against the previous period, share, margin and money owed. Pick one to see its monthly trend, top products, customers or salespeople, money owed and every invoice. A product also shows stock by batch and expiry.
  * **Click to follow the thread:** click any bar to open what is behind it, for example department → salesperson → customer → invoice lines. **Back** (Alt+Left) returns.
  * **Filters** for period (including custom dates), department and salesperson; every figure is compared with the previous period.
  * **Presentation mode** (full screen, Esc to exit), **Export PDF** of the current view, and a **Table** or **Export CSV** button on every chart and list. It refreshes every 5 minutes, so it suits a meeting-room screen.
* **Trial database:** a copy filled with clearly marked sample records (example hospitals, pharmacies and suppliers) for trying out the software. Both apps show an amber "Trial database" strip so it is never mistaken for live data.
* **Reports and CSV export:** stock summary, low stock, expiry, receivables, and sales by product, customer, salesperson or department.
* **Audit log.** Every change is recorded with who made it and when. The stock ledger and audit log are append-only at database level.

![EOS Dashboard](docs/screenshots/dashboard.png)

![EOS Dashboard: one salesperson](docs/screenshots/dashboard-salesperson.png)

![New invoice](docs/screenshots/new-invoice.png)

A sample invoice is in [`docs/sample-invoice.pdf`](docs/sample-invoice.pdf).

**User guide:** [`docs/User-Guide.pdf`](docs/User-Guide.pdf) has step-by-step instructions for every screen, a first-time setup checklist, a status reference and troubleshooting. It is also built into both apps: click **Help** (or press F1). To rebuild it after changing the app, run `tools/capture_guide_screens.py` and then `tools/make_user_guide.py`.

**Deployment guide:** [`docs/Deployment-Guide.pdf`](docs/Deployment-Guide.pdf) is for the administrator: DigitalOcean setup with a connection pool, security, backups and restore tests, resilience, updates and checklists. Rebuild with `tools/make_deployment_guide.py`.

## Roles

| | Admin | Manager | Sales | Warehouse |
|---|:-:|:-:|:-:|:-:|
| Users, roles, company settings | ✔ | | | |
| Audit log | ✔ | ✔ | | |
| Products & prices (edit) | ✔ | ✔ | view | view, no prices |
| Customers | ✔ | ✔ | ✔ | |
| Suppliers | ✔ | ✔ | | view |
| Warehouses, departments | ✔ | ✔ | | |
| Stock: view | ✔ | ✔ | ✔ | ✔ |
| Stock: adjust / transfer | ✔ | ✔ | | ✔ |
| Purchase orders: create / approve | ✔ | ✔ | | |
| Purchase orders: receive goods | ✔ | ✔ | | ✔ |
| Customer orders: create | ✔ | ✔ | ✔ | |
| Customer orders: approve | ✔ | ✔ | | |
| Pick & dispatch | ✔ | ✔ | | ✔ |
| Invoices & payments | ✔ | ✔ | ✔ | |
| Void payments, cancel invoices | ✔ | ✔ | | |
| New invoice form (deducts stock) | ✔ | ✔ | ✔ | |
| Sales figures | all | all | own only | |
| EOS Dashboard app | ✔ | ✔ | | |
| Stock reports | ✔ | ✔ | ✔ | ✔ |
| Financial reports, cost & stock value | ✔ | ✔ | | |

The roles are defined in `ecl_inventory/security.py` (`ROLE_PERMISSIONS`). Every action is checked in the business-logic layer as well as hidden in the interface.

## Try it on one PC (sample data)

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m ecl_inventory init-db --admin-password test1234 --demo
python -m ecl_inventory              # main app
python -m ecl_inventory dashboard    # EOS Dashboard app
```

With no server configured, the app uses a local SQLite file, so you can try it on one PC. In the installed app, the same sample data is offered on the first-run screen ("Fill with sample data"). The sample data runs from April 2026 to today:
- 15 products, 7 example customers and 7 suppliers;
- about 150 invoices from all five warehouses;
- around 40 purchase orders into North Dagon Main, with stock sent from there to the branch warehouses;
- orders and purchase orders at every step, some overdue invoices, short-dated batches and low-stock items.

Every sample login uses the password **test1234**:

| Username | Password | Role |
|---|---|---|
| admin | test1234 | Admin |
| manager | test1234 | Manager |
| rico1, rico2 | test1234 | Sales (Ri and Co) |
| euc1, euc2 | test1234 | Sales (Eucalyptus) |
| warehouse | test1234 | Warehouse |

## Going live (shared database)

The full walk-through for non-technical administrators is **[docs/Deployment-Guide.pdf](docs/Deployment-Guide.pdf)**; the short technical version is **[docs/LIVE_DATABASE_SETUP.md](docs/LIVE_DATABASE_SETUP.md)**. In short:

1. Create a managed PostgreSQL database named `ecl_inventory` (DigitalOcean, Singapore) and, in the provider's console, a user `ecl_app`.
2. On the administrator's PC run `EucalyptusInventoryAdmin.exe setup-live --owner-url "<owner connection>" --app-password "<ecl_app password>"`. This creates the tables, the first Admin, the departments and warehouses, and restricts what `ecl_app` may do.
3. Create a connection pool (transaction mode, user `ecl_app`) so many PCs can share the plan's few connections.
4. On each PC, click **Database connection settings…** on the sign-in screen and enter the pool's host, port and name, user `ecl_app`, its password and SSL mode `require`.

If a PC holding the connection is lost, reset the `ecl_app` password (provider console, or `new-app-password`) and enter the new one on every PC.

For a shared trial database, create a second database (for example `ecl_trial`) on the same server and run `setup-live --demo` against it; staff switch between the two with **Database connection settings…**.

After installing a new version, the administrator signs in and clicks **Upgrade now (administrator)…** when the app says *Database upgrade needed*, then pastes the owner connection (used once, not saved). The command line does the same: `EucalyptusInventoryAdmin.exe upgrade-db --owner-url "<owner connection>"`.

To run your own server instead, `deploy/docker-compose.yml` starts PostgreSQL 16 with nightly backups; then run `setup-live` against it. Deployment can also set the connection with the `ECL_DATABASE_URL` environment variable.

## Building the apps

* **Automatically:** every push runs `.github/workflows/build-windows.yml`. It runs the tests on SQLite and PostgreSQL, then builds the Windows installer (`EucalyptusInventory-Setup`), the portable Windows folder (`EucalyptusInventory-portable`) and the Mac app (`EucalyptusInventory-mac`). Download them from the workflow run's **Artifacts** on GitHub.
* **By hand on a Windows PC:** run `packaging\build_windows.bat`. The installer needs [Inno Setup 6](https://jrsoftware.org/isinfo.php).
* **By hand on a Mac:** `pip install -r requirements-dev.txt && pyinstaller packaging/ecl_inventory.spec --noconfirm` produces `dist/EucalyptusInventory.app`.

### Mac version

The same program runs on macOS. Mac and Windows users share the same live database and see the same data at the same time. The Mac build is for Apple Silicon Macs (M1 or newer, macOS 12 or later).

The build is not yet signed with an Apple Developer ID, so the first time you open it macOS says it cannot verify the app. On macOS 15 and later click **Done**, then **System Settings → Privacy & Security → Open Anyway**; on older versions right-click (or Control-click) the app and choose **Open**. After that it opens normally. To remove this step for staff, the company can join the Apple Developer Program (US$99 a year) and the build can then be signed and notarised.

## Day-to-day workflow

Before the first day, enter stock already on the shelves with **Stock → Opening stock…** (one line per batch).


1. **Receive stock:** a Manager creates a purchase order and approves it. Warehouse staff open it, click **Receive goods**, and enter the quantity, batch number and expiry date from the packaging. One line can be split across several batches.
2. **Take an order:** Sales staff create a customer order (saved as a draft) and can see how much stock is available as they type.
3. **Approve:** a Manager clicks **Approve & reserve stock**. The batches that expire first are reserved. Batches that are expired, or inside the "minimum shelf life" setting, are skipped.
4. **Pick and dispatch:** Warehouse staff open **View / pick list** to see which batches to pick, then click **Mark picked** and **Dispatch**. Dispatch deducts the stock.
5. **Invoice:** Sales or a Manager clicks **Create invoice**, then opens or saves the PDF. Payments are recorded on the **Invoices** page.

For a counter sale or phone order that does not need the approval and picking steps, use **Invoices → New invoice…**: choose the department, customer, warehouse and products, and the invoice is issued straight away with stock deducted.

The lists refresh every 60 seconds, after every change, and when you press F5. Each user therefore sees other users' changes. Two people approving orders for the same stock at the same moment cannot oversell it; the test suite checks this against PostgreSQL.

## Development

```bash
pip install -r requirements-dev.txt
pytest -q                                   # SQLite
TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/ecl_test pytest -q   # PostgreSQL
```

```
ecl_inventory/
  models.py          database tables
  security.py        roles, permissions, password hashing
  services/          all business rules (the UI only calls these)
  invoice_pdf.py     invoice layout
  ui/                PySide6 desktop interface
  seed.py            first-run setup and demo data
  live.py            setup-live / upgrade-db for the cloud database
deploy/              docker-compose for PostgreSQL + backups, restricted app role
packaging/           PyInstaller spec (Windows + Mac), Inno Setup installer, Windows build script
tests/
```

## Versions

The current build is **0.2**; see [CHANGELOG.md](CHANGELOG.md) for what changed and how to get version 0.1 back. The first release for company use will be 1.0.

## Security notes

* Passwords are hashed with scrypt. New users and password resets require a new password at first sign-in. After 5 wrong passwords an account stays locked until an Admin unlocks it. There must always be at least one active Admin.
* Each PC connects straight to PostgreSQL (or its connection pool) using the shared `ecl_app` login. Role permissions are enforced by the app. Database-level protections (the restricted `ecl_app` login, append-only audit tables, locked invoice and payment columns, and optionally a firewall limited to office IPs) reduce the risk. However, a technically skilled employee who extracts the `ecl_app` password could bypass the app's role checks. If staff will connect from outside the office, or you need stronger separation, the next step is a small API server between the app and the database. The business logic is already separate (`services/`), so this can be added without rewriting the screens.
* Use `sslmode=require` (or `verify-full`) whenever the database is reached over the internet.

## Not yet included (next steps)

Burmese invoices (the code is in place but switched off until the layout is right) and Burmese screens, emailing invoices, customer returns and credit notes, customer licence checks, and controlled-drug handling. The data model leaves room for each.
