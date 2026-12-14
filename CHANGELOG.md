# Versions

Working versions are numbered 0.x while the company tries the software. The first
release for company use will be **version 1.0**.

To get an older version back: on GitHub open the branch's commit history, pick the
commit listed below and use *Browse files* / *Download ZIP*, or run
`git checkout <commit>` and build it as usual.

## 0.2

Needs the database upgrade: the administrator signs in and clicks **Upgrade now
(administrator)…**, then pastes the owner connection (or runs `upgrade-db`). Update every PC
together, 0.1 cannot use an upgraded database.

* **Export all data to Excel** (Admin, Company Settings): one workbook, a sheet per kind of
  data, names instead of ID numbers, all time or a date range.
* **EOS Dashboard web app** (phone, Managers and Admins, read-only): tap a salesperson,
  product or customer for its detail; Department and Salesperson filters; tap a warehouse
  for its products; refresh button. Wrong passwords there only pause sign-in for 15
  minutes and never lock the account; changing a password signs out every phone.
* **Customer orders**: Note box. Orders list shows Paid / Part paid / Unpaid / Overdue.
  File attachments are built but switched off to save database storage
  (`ATTACHMENTS_ENABLED` in `services/common.py`).
* **Picking**: warehouse staff can change which batches an approved order takes
  (*Change batches...* on the pick list); first-expiry-first stays the default.
* **Invoices**: company MMQR code printed with the amount due; voided payments shown
  greyed with who and why; title block labels no longer overlap.
* **Cancel invoice** (Managers and Admins): for an invoice entered by mistake with no
  payments. The goods go back into their batches, the order and invoice show CANCELLED,
  and it no longer counts in sales, money owed, reports or the dashboard. The PDF prints
  CANCELLED in red.
* **Sort box** on orders, invoices, purchase orders, stock, master data and every
  dashboard list; long lists show the newest 5,000 with a note.
* **Supplier returns**: hold damaged stock on receipt or later, return it to the
  supplier, record refund, credit or replacement; summary by supplier.
* **Purchasing**: Damaged / on hold column when receiving; Close short.
* **Users**: Sales staff belong to one department and see that department's orders and
  invoices. After 5 wrong passwords an account stays locked until an Admin clicks
  *Unlock*; the Users list shows Locked / Active / Disabled.
* **EOS Dashboard**: Salespeople, Products, Customers, Departments and Warehouses tabs
  now share the Overview's look (key figures, monthly bars, ranked lists with change).
* **Live database**: works through a connection pool in transaction mode (DigitalOcean's
  PgBouncer), so many PCs can share a small plan; `new-app-password` command; setup accepts
  an `ecl_app` login created in the provider's console.
* **Burmese invoices** are switched off for now (the code stays, to be finished later).
* Code cleanup: unused code removed, invoice status filters and dashboard totals worked
  out by the database, review fixes across services and screens.
* **Guides**: full User Guide, and a Deployment Guide for the administrator
  (`docs/Deployment-Guide.pdf`).

## 0.1 — commit `210ca58`

First trial build: inventory, customer and purchase orders, invoices and payments,
reports, EOS Dashboard (new Overview), sample data from April 2026.
