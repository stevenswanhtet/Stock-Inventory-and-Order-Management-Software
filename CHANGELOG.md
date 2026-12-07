# Versions

Working versions are numbered 0.x while the company tries the software. The first
release for company use will be **version 1.0**.

To get an older version back: on GitHub open the branch's commit history, pick the
commit listed below and use *Browse files* / *Download ZIP*, or run
`git checkout <commit>` and build it as usual.

## 0.2

Needs the database upgrade (`upgrade-db` with the owner connection); update every PC
together, 0.1 cannot use an upgraded database.

* **Customer orders**: Note box and file attachments (PDF, pictures, Word, Excel, up to
  10 MB each, kept in the database). Orders list shows Paid / Part paid / Unpaid / Overdue
  and the number of files.
* **Invoices**: print in English or Burmese (default per customer; Burmese headings,
  terms and amount in words, Padauk font); Burmese company address; company MMQR code
  printed with the amount due; voided payments shown greyed with who and why; title
  block labels no longer overlap.
* **Sort box** on orders, invoices, purchase orders, stock, master data and every
  dashboard list; long lists show the newest 1,000 with a note.
* **Supplier returns**: hold damaged stock on receipt or later, return it to the
  supplier, record refund, credit or replacement; summary by supplier.
* **Purchasing**: Damaged / on hold column when receiving; Close short.
* **Users**: Sales staff belong to one department and see that department's orders and
  invoices; account locks for 15 minutes after 5 wrong passwords.
* **EOS Dashboard**: Salespeople, Products, Customers, Departments and Warehouses tabs
  now share the Overview's look (key figures, monthly bars, ranked lists with change).
* Review fixes across services, the restricted database login and the user guide.

## 0.1 — commit `210ca58`

First trial build: inventory, customer and purchase orders, invoices and payments,
reports, EOS Dashboard (new Overview), sample data from April 2026.
