# Eucalyptus Co.Ltd: Stock Inventory & Order Management

A Windows desktop application for a pharmaceutical distributor. Every user works on one shared, live PostgreSQL database. Each user has a role, and the role decides which screens and actions they can use.

* **Batch and expiry tracking.** Stock is held per product, batch and warehouse. Orders take the batch that expires first (first-expiry-first-out). Expired stock is never sold.
* **Several warehouses** (set up for three in North Dagon), with transfers between them. One is marked as the **official** (registered) warehouse: it is listed first and is the default for new orders and purchase orders. There is always exactly one official warehouse, and it cannot be made inactive.
* **Purchasing:** suppliers, purchase orders, approval, and goods receiving that records the batch number and expiry date.
* **Customer orders:** Draft → Approved (stock reserved) → Picked → Dispatched → Invoiced.
* **Invoice PDFs** with your logo, batch and expiry on every line, commercial tax, the amount in words, bank details and signature blocks.
* **Payment tracking:** Unpaid, Partly Paid, Paid or Overdue, plus an aged-receivables report.
* **Dashboard, reports and CSV export:** stock summary, low stock, expiry, receivables, sales.
* **Audit log.** Every change is recorded with who made it and when. The stock ledger and audit log are append-only at database level.

![Dashboard](docs/screenshots/dashboard.png)

A sample invoice is in [`docs/sample-invoice.pdf`](docs/sample-invoice.pdf).

## Roles

| | Admin | Manager | Sales | Warehouse |
|---|:-:|:-:|:-:|:-:|
| Users, roles, company settings | ✔ | | | |
| Audit log | ✔ | ✔ | | |
| Products & prices (edit) | ✔ | ✔ | view | view, no prices |
| Customers | ✔ | ✔ | ✔ | |
| Suppliers | ✔ | ✔ | | view |
| Warehouses | ✔ | ✔ | | |
| Stock: view | ✔ | ✔ | ✔ | ✔ |
| Stock: adjust / transfer | ✔ | ✔ | | ✔ |
| Purchase orders: create / approve | ✔ | ✔ | | |
| Purchase orders: receive goods | ✔ | ✔ | | ✔ |
| Customer orders: create | ✔ | ✔ | ✔ | |
| Customer orders: approve | ✔ | ✔ | | |
| Pick & dispatch | ✔ | ✔ | | ✔ |
| Invoices & payments | ✔ | ✔ | ✔ | |
| Stock reports | ✔ | ✔ | ✔ | ✔ |
| Financial reports, cost & stock value | ✔ | ✔ | | |

The roles are defined in `ecl_inventory/security.py` (`ROLE_PERMISSIONS`). Every action is checked in the business-logic layer as well as hidden in the interface.

## Try it on one PC (demo data)

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m ecl_inventory init-db --admin-password Admin12345 --demo
python -m ecl_inventory
```

With no server configured, the app uses a local SQLite file, so you can try it on one PC. Demo logins:

| Username | Password | Role |
|---|---|---|
| admin | Admin12345 | Admin |
| manager | Demo12345 | Manager |
| sales | Demo12345 | Sales |
| warehouse | Demo12345 | Warehouse |

## Going live (shared database)

1. **Database server.** On a cloud VM (AWS, DigitalOcean, Azure, etc.) or an office server with Docker:
   ```bash
   cd deploy
   cp .env.example .env        # set a strong OWNER_PASSWORD
   docker compose up -d        # PostgreSQL 16 + nightly backups into deploy/backups/
   ```
   Firewall: allow port 5432 **only** from the office IP address(es) or your VPN.
2. **Create the tables and the first Admin.** From any PC with the source code:
   ```bash
   python -m ecl_inventory init-db --database-url "postgresql+psycopg://ecl_owner:<OWNER_PASSWORD>@<server>:5432/ecl_inventory" --admin-user admin
   ```
3. **Create the restricted login for the app.** It cannot change the schema, and it cannot edit or delete the audit trail or stock ledger:
   ```bash
   psql "postgresql://ecl_owner@<server>:5432/ecl_inventory" -v app_password="'<APP_PASSWORD>'" -f deploy/app_role.sql
   ```
4. **Install the app on each PC** (see below). On the sign-in screen, click **Database connection settings…** and enter the server address, database `ecl_inventory`, user `ecl_app` and the app password. Click **Test connection**, then **Save**. The setting is stored in `%APPDATA%\EucalyptusInventory\config.ini`.
5. Sign in as **admin**. On **Warehouses**, create the three North Dagon warehouses and tick **Official warehouse** on the registered one. Fill in **Company Settings** (address, tax ID, bank details and so on; placeholders are in square brackets). Then create the warehouses, users, products, customers and suppliers.

Alternatively, deployment can set the connection with the `ECL_DATABASE_URL` environment variable.

## Building the Windows installer

* **Automatically:** every push runs `.github/workflows/build-windows.yml`. It runs the tests on SQLite and PostgreSQL, then builds `EucalyptusInventory-Setup-1.0.0.exe`. Download it from the workflow run's **Artifacts** on GitHub.
* **By hand on a Windows PC:** run `packaging\build_windows.bat`. The installer needs [Inno Setup 6](https://jrsoftware.org/isinfo.php).

## Day-to-day workflow

1. **Receive stock:** a Manager creates a purchase order and approves it. Warehouse staff open it, click **Receive goods**, and enter the quantity, batch number and expiry date from the packaging. One line can be split across several batches.
2. **Take an order:** Sales staff create a customer order (saved as a draft) and can see how much stock is available as they type.
3. **Approve:** a Manager clicks **Approve & reserve stock**. The batches that expire first are reserved. Batches that are expired, or inside the "minimum shelf life" setting, are skipped.
4. **Pick and dispatch:** Warehouse staff open **View / pick list** to see which batches to pick, then click **Mark picked** and **Dispatch**. Dispatch deducts the stock.
5. **Invoice:** Sales or a Manager clicks **Create invoice**, then opens or saves the PDF. Payments are recorded on the **Invoices** page.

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
deploy/              docker-compose for PostgreSQL + backups, restricted app role
packaging/           PyInstaller spec, Inno Setup installer, Windows build script
tests/
```

## Security notes

* Passwords are hashed with scrypt. New users and password resets require a new password at first sign-in. There must always be at least one active Admin.
* Each PC connects straight to PostgreSQL using the shared `ecl_app` login. Role permissions are enforced by the app. Database-level protections (the restricted `ecl_app` login, append-only audit tables, a firewall limited to office IPs) reduce the risk. However, a technically skilled employee who extracts the `ecl_app` password could bypass the app's role checks. If staff will connect from outside the office, or you need stronger separation, the next step is a small API server between the app and the database. The business logic is already separate (`services/`), so this can be added without rewriting the screens.
* Use `sslmode=require` (or `verify-full`) whenever the database is reached over the internet.

## Not yet included (next steps)

Burmese language, emailing invoices, credit notes and returns, customer licence checks, and controlled-drug handling. The data model leaves room for each.
