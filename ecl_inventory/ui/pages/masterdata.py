"""Products, customers, suppliers and warehouses."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QPushButton

from ...models import Customer, Department, Product, Supplier, Warehouse
from ...security import Perm
from ...services import catalog
from ...services.catalog import INVOICE_LANGUAGES
from ...services.common import get_settings
from ...services.sales import list_departments
from ..widgets import Column, DataTable, Field, FormDialog, Page, fmt_rate, primary_button, run_service


class _MasterPage(Page):
    """Shared list + add/edit behaviour."""

    edit_perm: Perm
    model = None
    entity = ""

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.search = self.search_box(f"Search {self.entity.lower()}s...")
        self.show_inactive = QCheckBox("Show inactive")
        self.show_inactive.toggled.connect(lambda _c: self.refresh())
        self.add_btn = primary_button(f"New {self.entity.lower()}")
        self.edit_btn = QPushButton("Edit")
        self.export_btn = QPushButton("Export CSV")
        self.add_btn.clicked.connect(lambda: self.open_editor(None))
        self.edit_btn.clicked.connect(lambda: self.open_editor(self.table.selected_id()))
        self.export_btn.clicked.connect(lambda: self.table.export_csv(self, f"{self.entity.lower()}s.csv"))
        can_edit = ctx.can(self.edit_perm)
        self.add_btn.setVisible(can_edit)
        self.edit_btn.setVisible(can_edit)
        self.table = DataTable(self.columns())
        titles = [c.title for c in self.table.columns]
        name_col = next((titles.index(t) for t in ("Name", "Product") if t in titles), 0)
        opts = [("Name A-Z", name_col, False)]
        if titles[0] in ("Code", "SKU") and name_col != 0:
            opts.append((f"{titles[0]}", 0, False))
        if "Category" in titles:
            opts.append(("Category", titles.index("Category"), False))
        self.sort = self.sort_box(self.table, opts)
        self.toolbar(self.search, self.show_inactive, self.sort, self.add_btn, self.edit_btn,
                     self.export_btn, stretch_at=3)
        if can_edit:
            self.table.activated_id.connect(self.open_editor)
        self.layout_.addWidget(self.table)

    def columns(self) -> list[Column]:
        raise NotImplementedError

    def fields(self) -> list[Field]:
        raise NotImplementedError

    def save(self, session, values: dict, obj_id):
        raise NotImplementedError

    def defaults(self, session) -> dict:
        return {}

    def open_editor(self, obj_id) -> None:
        if not self.ctx.can(self.edit_perm):
            return
        values: dict = {}

        def load(s):
            if obj_id is None:
                return self.defaults(s)
            obj = s.get(self.model, obj_id)
            return {f.key: getattr(obj, f.key) for f in self.fields()}

        values = run_service(self, load)
        if values is None:
            return
        title = f"Edit {self.entity.lower()}" if obj_id else f"New {self.entity.lower()}"

        def submit(vals: dict) -> bool:
            ok = run_service(self, self.save, vals, obj_id)
            return ok is not None

        if FormDialog(self, title, self.fields(), values, submit, columns=2).exec():
            self.ctx.data_changed()


class ProductsPage(_MasterPage):
    title = "Products"
    edit_perm = Perm.EDIT_PRODUCTS
    model = Product
    entity = "Product"

    def columns(self):
        cols = [Column("SKU"), Column("Product", stretch=True), Column("Generic name"),
                Column("Pack"), Column("Category"), Column("Manufacturer")]
        if self.ctx.can(Perm.VIEW_PRICES):
            cols += [Column(f"Price ({self.ctx.currency})", True), Column("Tax %", True)]
        if self.ctx.can(Perm.VIEW_COSTS):
            cols.append(Column("Cost", True))
        cols += [Column("Reorder at", True), Column("Active")]
        return cols

    def fields(self):
        return [
            Field("sku", "SKU / Code", required=True),
            Field("name", "Brand / product name", required=True),
            Field("generic_name", "Generic name (INN)"),
            Field("strength", "Strength", hint="e.g. 500 mg, 5 mg/ml"),
            Field("dosage_form", "Dosage form", hint="Tablet, Capsule, Syrup, Injection..."),
            Field("pack_size", "Pack size", hint="e.g. 10 x 10 tablets"),
            Field("unit", "Selling unit", hint="Unit used for quantities: Box, Bottle, Vial..."),
            Field("category", "Category"),
            Field("manufacturer", "Manufacturer"),
            Field("storage_conditions", "Storage conditions", hint="e.g. Store below 25°C"),
            Field("sell_price", f"Selling price ({self.ctx.currency})", "decimal",
                  decimals=self.ctx.decimals),
            Field("cost_price", f"Standard cost ({self.ctx.currency})", "decimal",
                  decimals=self.ctx.decimals),
            Field("tax_rate", "Commercial tax %", "decimal", maximum=100,
                  hint="0 for exempt medicines"),
            Field("reorder_level", "Reorder level", "int", hint="Warn when available stock falls to this"),
            Field("active", "Active", "bool"),
        ]

    def defaults(self, s):
        return {"unit": "Box", "active": True, "tax_rate": get_settings(s).default_tax_rate}

    def save(self, s, vals, obj_id):
        return catalog.save_product(s, self.ctx.user, vals, obj_id)

    def refresh(self):
        def load(s):
            out = []
            for p in catalog.list_products(s, self.ctx.user, self.search.text(),
                                           self.show_inactive.isChecked()):
                cells = [p.sku, p.display_name, p.generic_name, p.pack_size, p.category, p.manufacturer]
                if self.ctx.can(Perm.VIEW_PRICES):
                    cells += [(self.ctx.money(p.sell_price), p.sell_price), (fmt_rate(p.tax_rate), p.tax_rate)]
                if self.ctx.can(Perm.VIEW_COSTS):
                    cells.append((self.ctx.money(p.cost_price), p.cost_price))
                cells += [p.reorder_level, "Yes" if p.active else "No"]
                out.append((p.id, cells))
            return out
        rows = run_service(self, load)
        if rows is not None:
            self.table.set_rows(rows)


class CustomersPage(_MasterPage):
    title = "Customers"
    edit_perm = Perm.EDIT_CUSTOMERS
    model = Customer
    entity = "Customer"

    def columns(self):
        return [Column("Code"), Column("Name", stretch=True), Column("Type"), Column("Contact"),
                Column("Phone"), Column("Email"), Column("Terms (days)", True), Column("Active")]

    def fields(self):
        return [
            Field("code", "Customer code", required=True),
            Field("name", "Name", required=True),
            Field("customer_type", "Type", "combo", options=[(t, t) for t in (
                "Pharmacy", "Hospital", "Clinic", "Wholesaler", "Government", "NGO", "Other")]),
            Field("contact_person", "Contact person"),
            Field("phone", "Phone"),
            Field("email", "Email"),
            Field("tax_id", "Tax ID"),
            Field("billing_address", "Billing address", "multiline"),
            Field("delivery_address", "Delivery address", "multiline", hint="Leave blank if same as billing"),
            Field("payment_terms_days", "Payment terms (days)", hint="Blank = company default"),
            Field("credit_limit", f"Credit limit ({self.ctx.currency})", "decimal",
                  decimals=self.ctx.decimals),
            Field("invoice_language", "Invoice language", "combo",
                  options=[(v, k) for k, v in INVOICE_LANGUAGES.items()],
                  hint="Language invoices for this customer print in (can be changed when printing)"),
            Field("active", "Active", "bool"),
        ]

    def defaults(self, s):
        return {"customer_type": "Pharmacy", "active": True}

    def save(self, s, vals, obj_id):
        return catalog.save_customer(s, self.ctx.user, vals, obj_id)

    def refresh(self):
        rows = run_service(self, lambda s: [
            (c.id, [c.code, c.name, c.customer_type, c.contact_person, c.phone, c.email,
                    "" if c.payment_terms_days is None else c.payment_terms_days,
                    "Yes" if c.active else "No"])
            for c in catalog.list_customers(s, self.ctx.user, self.search.text(),
                                            self.show_inactive.isChecked())])
        if rows is not None:
            self.table.set_rows(rows)


class SuppliersPage(_MasterPage):
    title = "Suppliers"
    edit_perm = Perm.EDIT_SUPPLIERS
    model = Supplier
    entity = "Supplier"

    def columns(self):
        return [Column("Code"), Column("Name", stretch=True), Column("Contact"), Column("Phone"),
                Column("Email"), Column("Active")]

    def fields(self):
        return [Field("code", "Supplier code", required=True), Field("name", "Name", required=True),
                Field("contact_person", "Contact person"), Field("phone", "Phone"),
                Field("email", "Email"), Field("address", "Address", "multiline"),
                Field("active", "Active", "bool")]

    def save(self, s, vals, obj_id):
        return catalog.save_supplier(s, self.ctx.user, vals, obj_id)

    def refresh(self):
        rows = run_service(self, lambda s: [
            (x.id, [x.code, x.name, x.contact_person, x.phone, x.email, "Yes" if x.active else "No"])
            for x in catalog.list_suppliers(s, self.ctx.user, self.search.text(),
                                            self.show_inactive.isChecked())])
        if rows is not None:
            self.table.set_rows(rows)


class WarehousesPage(_MasterPage):
    title = "Warehouses"
    edit_perm = Perm.EDIT_WAREHOUSES
    model = Warehouse
    entity = "Warehouse"

    def columns(self):
        return [Column("Code"), Column("Name"), Column("Address", stretch=True), Column("Official"),
                Column("Active")]

    def fields(self):
        return [Field("code", "Code", required=True, hint="Short code, e.g. WH1"),
                Field("name", "Name", required=True), Field("address", "Address", "multiline"),
                Field("is_official", "Official warehouse", "bool",
                      hint="The registered warehouse. Only one can be official; it is the default "
                           "for new orders and purchase orders."),
                Field("active", "Active", "bool")]

    def defaults(self, s):
        return {"active": True, "is_official": False}

    def save(self, s, vals, obj_id):
        return catalog.save_warehouse(s, self.ctx.user, vals, obj_id)

    def refresh(self):
        text = self.search.text().lower()
        rows = run_service(self, lambda s: [
            (w.id, [w.code, w.name, " ".join(w.address.split()), "Yes" if w.is_official else "",
                    "Yes" if w.active else "No"])
            for w in catalog.list_warehouses(s, self.show_inactive.isChecked())
            if not text or text in f"{w.code} {w.name}".lower()])
        if rows is not None:
            self.table.set_rows(rows)


class DepartmentsPage(_MasterPage):
    title = "Departments"
    edit_perm = Perm.EDIT_DEPARTMENTS
    model = Department
    entity = "Department"

    def columns(self):
        return [Column("Code"), Column("Name", stretch=True), Column("Active")]

    def fields(self):
        return [Field("code", "Code", required=True, hint="Short code, e.g. RICO"),
                Field("name", "Name", required=True,
                      hint="Used to group orders, invoices and sales figures. "
                           "Invoices themselves always show the billing company only."),
                Field("active", "Active", "bool")]

    def defaults(self, s):
        return {"active": True}

    def save(self, s, vals, obj_id):
        return catalog.save_department(s, self.ctx.user, vals, obj_id)

    def refresh(self):
        text = self.search.text().lower()
        rows = run_service(self, lambda s: [
            (d.id, [d.code, d.name, "Yes" if d.active else "No"])
            for d in list_departments(s, self.show_inactive.isChecked())
            if not text or text in f"{d.code} {d.name}".lower()])
        if rows is not None:
            self.table.set_rows(rows)
