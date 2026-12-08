"""Database schema (SQLAlchemy ORM).

Money is stored as NUMERIC(16, 2) and handled as ``Decimal`` throughout.
Quantities are whole units (packs/boxes as defined per product).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, LargeBinary,
    Numeric, String, Text, UniqueConstraint, and_,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .clock import utcnow  # noqa: F401  (UTC, corrected by the server clock; re-exported)

Money = Numeric(16, 2)
Rate = Numeric(6, 2)


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Users & settings
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # Sales staff see the orders and invoices of their own department.
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    # After repeated wrong passwords the account is locked until an Admin unlocks it.
    # ``locked_until`` holds the time it was locked (None = not locked); the name is kept
    # from an earlier version so no database change is needed.
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    department: Mapped["Department | None"] = relationship()


class CompanySettings(Base):
    """Single-row table holding company details printed on documents."""

    __tablename__ = "company_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(200), default="EOS Distribution")
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    website: Mapped[str] = mapped_column(String(120), default="")
    registration_no: Mapped[str] = mapped_column(String(100), default="")
    tax_id: Mapped[str] = mapped_column(String(100), default="")
    bank_details: Mapped[str] = mapped_column(Text, default="")
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    invoice_footer: Mapped[str] = mapped_column(Text, default="")
    currency_code: Mapped[str] = mapped_column(String(10), default="MMK")
    currency_decimals: Mapped[int] = mapped_column(Integer, default=0)
    default_tax_rate: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    expiry_warning_days: Mapped[int] = mapped_column(Integer, default=90)
    min_shelf_life_days: Mapped[int] = mapped_column(Integer, default=0)
    logo_png: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Company address in Burmese, printed on Burmese invoices (company name stays English).
    address_my: Mapped[str] = mapped_column(Text, default="")
    # The company's MMQR payment code (image), printed on invoices with the amount due.
    mmqr_png: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Practice database with sample records: both apps show a "TRAINING" banner.
    training_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    # Highest total discount (% of the gross amount) Sales staff may give without a manager.
    max_sales_discount_pct: Mapped[int] = mapped_column(Integer, default=100)


class SchemaInfo(Base):
    """Records which schema version the database is on (see ``db.SCHEMA_VERSION``)."""

    __tablename__ = "schema_info"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Department(Base):
    """Business unit an order/invoice belongs to (e.g. 'Ri and Co', 'Eucalyptus').

    Used for reporting only; invoices are always issued in the company's name.
    """

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DocumentSequence(Base):
    """Gap-free numbering per document type and year (INV-2026-00001)."""

    __tablename__ = "document_sequences"
    __table_args__ = (UniqueConstraint("doc_type", "year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(10))
    year: Mapped[int] = mapped_column(Integer)
    next_value: Mapped[int] = mapped_column(Integer, default=1)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(50))
    entity: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[str] = mapped_column(Text, default="")

    user: Mapped[User | None] = relationship()


# ---------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------

class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(Text, default="")
    # The officially registered/licensed warehouse. Exactly one should be set; it is
    # listed first and is the default for new orders and purchase orders.
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    @property
    def label(self) -> str:
        return f"{self.code} - {self.name}" + (" (official)" if self.is_official else "")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("sell_price >= 0", name="ck_product_price"),
        CheckConstraint("tax_rate >= 0", name="ck_product_tax"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    generic_name: Mapped[str] = mapped_column(String(200), default="")
    strength: Mapped[str] = mapped_column(String(60), default="")
    dosage_form: Mapped[str] = mapped_column(String(60), default="")
    pack_size: Mapped[str] = mapped_column(String(60), default="")
    unit: Mapped[str] = mapped_column(String(20), default="Box")
    category: Mapped[str] = mapped_column(String(80), default="")
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    sell_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    cost_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    tax_rate: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    storage_conditions: Mapped[str] = mapped_column(String(120), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    @property
    def display_name(self) -> str:
        bits = [self.name]
        if self.strength:
            bits.append(self.strength)
        if self.dosage_form:
            bits.append(self.dosage_form)
        return " ".join(bits)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    customer_type: Mapped[str] = mapped_column(String(40), default="Pharmacy")
    contact_person: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(60), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    billing_address: Mapped[str] = mapped_column(Text, default="")
    delivery_address: Mapped[str] = mapped_column(Text, default="")
    tax_id: Mapped[str] = mapped_column(String(60), default="")
    payment_terms_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    credit_limit: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    # Default language of this customer's invoices: "en" (English) or "my" (Burmese).
    invoice_language: Mapped[str] = mapped_column(String(5), default="en")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_person: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(60), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------------------
# Stock
# ---------------------------------------------------------------------------

class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (UniqueConstraint("product_id", "batch_no"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    batch_no: Mapped[str] = mapped_column(String(60))
    expiry_date: Mapped[dt.date] = mapped_column(Date, index=True)
    manufacture_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    unit_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    product: Mapped[Product] = relationship()


class StockLevel(Base):
    """Quantity of one batch held in one warehouse."""

    __tablename__ = "stock_levels"
    __table_args__ = (
        UniqueConstraint("batch_id", "warehouse_id"),
        CheckConstraint("quantity >= 0", name="ck_stock_qty"),
        CheckConstraint("reserved >= 0", name="ck_stock_reserved"),
        CheckConstraint("reserved <= quantity", name="ck_stock_reserved_le_qty"),
        CheckConstraint("held >= 0", name="ck_stock_held"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    # On hold (e.g. damaged on arrival): kept apart, never sold or transferred.
    held: Mapped[int] = mapped_column(Integer, default=0)

    batch: Mapped[Batch] = relationship()
    warehouse: Mapped[Warehouse] = relationship()

    @property
    def available(self) -> int:
        return self.quantity - self.reserved - self.held


class StockMovement(Base):
    """Immutable stock ledger. Every change to StockLevel.quantity is logged here."""

    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    quantity: Mapped[int] = mapped_column(Integer)  # +in / -out
    movement_type: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(60), default="")
    note: Mapped[str] = mapped_column(Text, default="")

    batch: Mapped[Batch] = relationship()
    warehouse: Mapped[Warehouse] = relationship()
    user: Mapped[User | None] = relationship()


# ---------------------------------------------------------------------------
# Purchasing
# ---------------------------------------------------------------------------

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)
    order_date: Mapped[dt.date] = mapped_column(Date)
    expected_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    supplier_ref: Mapped[str] = mapped_column(String(60), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # Extra discount on the whole order, on top of any line discounts:
    # "" (none), "pct" (value is a percentage) or "amount" (value is money).
    extra_discount_type: Mapped[str] = mapped_column(String(10), default="")
    extra_discount_value: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    discount_reason: Mapped[str] = mapped_column(String(120), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # Closed before everything arrived (the supplier will not send the rest).
    close_reason: Mapped[str] = mapped_column(String(200), default="")

    supplier: Mapped[Supplier] = relationship()
    warehouse: Mapped[Warehouse] = relationship()
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    approved_by: Mapped[User | None] = relationship(foreign_keys=[approved_by_id])
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="PurchaseOrderLine.id")


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_pol_qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    quantity_received: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship()

    @property
    def outstanding(self) -> int:
        return max(self.quantity - self.quantity_received, 0)


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------

class SalesOrder(Base):
    __tablename__ = "sales_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True,
                                                      index=True)
    salesperson_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True,
                                                       index=True)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)
    order_date: Mapped[dt.date] = mapped_column(Date)
    customer_ref: Mapped[str] = mapped_column(String(60), default="")
    delivery_address: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # Extra discount on the whole order, on top of any line discounts:
    # "" (none), "pct" (value is a percentage) or "amount" (value is money).
    extra_discount_type: Mapped[str] = mapped_column(String(10), default="")
    extra_discount_value: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    discount_reason: Mapped[str] = mapped_column(String(120), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    picked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    dispatched_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    picked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    dispatched_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    customer: Mapped[Customer] = relationship()
    warehouse: Mapped[Warehouse] = relationship()
    department: Mapped[Department | None] = relationship()
    salesperson: Mapped[User | None] = relationship(foreign_keys=[salesperson_id])
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    approved_by: Mapped[User | None] = relationship(foreign_keys=[approved_by_id])
    picked_by: Mapped[User | None] = relationship(foreign_keys=[picked_by_id])
    dispatched_by: Mapped[User | None] = relationship(foreign_keys=[dispatched_by_id])
    lines: Mapped[list["SalesOrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="SalesOrderLine.id")
    invoice: Mapped["Invoice | None"] = relationship(back_populates="order", uselist=False)
    attachments: Mapped[list["OrderAttachment"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderAttachment.id")


class OrderAttachment(Base):
    """A file kept with a customer order (e.g. the customer's own order, a prescription)."""
    __tablename__ = "order_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer, default=0)
    # Loaded only when the file is opened, so order lists stay fast.
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    order: Mapped[SalesOrder] = relationship(back_populates="attachments")
    uploaded_by: Mapped[User | None] = relationship()


class SalesOrderLine(Base):
    __tablename__ = "sales_order_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sol_qty"),
        CheckConstraint("discount_pct >= 0 AND discount_pct <= 100", name="ck_sol_discount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount_pct: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    tax_rate: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))

    order: Mapped[SalesOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship()
    allocations: Mapped[list["Allocation"]] = relationship(
        back_populates="line", cascade="all, delete-orphan", order_by="Allocation.id")


class Allocation(Base):
    """Stock of a specific batch reserved (then dispatched) for an order line."""

    __tablename__ = "allocations"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_alloc_qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("sales_order_lines.id", ondelete="CASCADE"))
    stock_level_id: Mapped[int] = mapped_column(ForeignKey("stock_levels.id"))
    quantity: Mapped[int] = mapped_column(Integer)

    line: Mapped[SalesOrderLine] = relationship(back_populates="allocations")
    stock_level: Mapped[StockLevel] = relationship()


# ---------------------------------------------------------------------------
# Invoicing
# ---------------------------------------------------------------------------

class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True,
                                                      index=True)
    salesperson_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True,
                                                       index=True)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date] = mapped_column(Date, index=True)
    # Customer details are copied so a reprint always matches the original.
    bill_to_name: Mapped[str] = mapped_column(String(200))
    bill_to_address: Mapped[str] = mapped_column(Text, default="")
    bill_to_tax_id: Mapped[str] = mapped_column(String(60), default="")
    ship_to_address: Mapped[str] = mapped_column(Text, default="")
    customer_ref: Mapped[str] = mapped_column(String(60), default="")
    subtotal: Mapped[Decimal] = mapped_column(Money)
    discount_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # line + extra
    extra_discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # whole-invoice part
    discount_reason: Mapped[str] = mapped_column(String(120), default="")
    tax_total: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    amount_paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    # An invoice issued by mistake is cancelled, never deleted: it keeps its number and stays
    # on record, but no longer counts in sales or money owed.
    cancelled_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(200), default="")

    order: Mapped[SalesOrder] = relationship(back_populates="invoice")
    customer: Mapped[Customer] = relationship()
    department: Mapped[Department | None] = relationship()
    salesperson: Mapped[User | None] = relationship(foreign_keys=[salesperson_id])
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    cancelled_by: Mapped[User | None] = relationship(foreign_keys=[cancelled_by_id])
    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.position")
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="Payment.payment_date")

    @property
    def balance(self) -> Decimal:
        return Decimal(0) if self.cancelled_at else self.total - self.amount_paid

    def status_on(self, today: dt.date) -> str:
        if self.cancelled_at:
            return "CANCELLED"
        if self.balance <= 0:
            return "PAID"
        if today > self.due_date:
            return "OVERDUE"
        if self.amount_paid > 0:
            return "PARTIALLY PAID"
        return "UNPAID"


def invoice_counts():
    """SQL condition: the invoice counts in sales and receivables (it is not cancelled)."""
    return Invoice.cancelled_at.is_(None)


def open_invoice():
    """SQL condition: the invoice still has money to collect."""
    return and_(Invoice.cancelled_at.is_(None), Invoice.total > Invoice.amount_paid)


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    sku: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300))
    batch_no: Mapped[str] = mapped_column(String(60), default="")
    expiry_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    unit: Mapped[str] = mapped_column(String(20), default="")
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount_pct: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    tax_rate: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    net_amount: Mapped[Decimal] = mapped_column(Money)   # after all discounts, before tax
    # This line's share of the whole-invoice discount (already taken off net_amount).
    extra_discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)
    # Purchase cost of the batch shipped (per unit), for margin reporting. Not printed.
    unit_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_payment_amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    payment_date: Mapped[dt.date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[str] = mapped_column(String(40), default="Bank transfer")
    reference: Mapped[str] = mapped_column(String(80), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    recorded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    # A payment entered in error is voided, never deleted: it stays on record.
    voided: Mapped[bool] = mapped_column(Boolean, default=False)
    voided_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    voided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    void_reason: Mapped[str] = mapped_column(String(200), default="")

    invoice: Mapped[Invoice] = relationship(back_populates="payments")
    recorded_by: Mapped[User | None] = relationship(foreign_keys=[recorded_by_id])
    voided_by: Mapped[User | None] = relationship(foreign_keys=[voided_by_id])



# ---------------------------------------------------------------------------
# Supplier returns (damaged / wrong goods sent back for a refund, credit or replacement)
# ---------------------------------------------------------------------------

class SupplierReturn(Base):
    __tablename__ = "supplier_returns"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    purchase_order_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"), nullable=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    # AWAITING (refund) -> REFUNDED / CREDITED / REPLACED
    status: Mapped[str] = mapped_column(String(20), default="AWAITING", index=True)
    return_date: Mapped[dt.date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(60), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))   # at purchase cost
    # How the supplier settled it.
    settled_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    settled_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    settle_method: Mapped[str] = mapped_column(String(40), default="")
    settle_reference: Mapped[str] = mapped_column(String(80), default="")
    # For a credit: the purchase order it was used on (blank = not used yet).
    credit_used_on: Mapped[str] = mapped_column(String(30), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    settled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    supplier: Mapped[Supplier] = relationship()
    purchase_order: Mapped[PurchaseOrder | None] = relationship()
    warehouse: Mapped[Warehouse] = relationship()
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    settled_by: Mapped[User | None] = relationship(foreign_keys=[settled_by_id])
    lines: Mapped[list["SupplierReturnLine"]] = relationship(
        back_populates="supplier_return", cascade="all, delete-orphan",
        order_by="SupplierReturnLine.id")


class SupplierReturnLine(Base):
    __tablename__ = "supplier_return_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_srl_qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("supplier_returns.id", ondelete="CASCADE"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    from_hold: Mapped[bool] = mapped_column(Boolean, default=False)

    supplier_return: Mapped[SupplierReturn] = relationship(back_populates="lines")
    batch: Mapped[Batch] = relationship()
