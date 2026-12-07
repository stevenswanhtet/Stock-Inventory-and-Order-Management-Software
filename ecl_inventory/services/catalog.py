"""Master data: products, customers, suppliers, warehouses, company settings."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import CompanySettings, Customer, Department, Product, Supplier, Warehouse
from ..security import CurrentUser, Perm
from .common import ValidationError, audit, get_or_404, get_settings, require, to_decimal


def _text(data: dict, key: str, required: bool = False, label: str | None = None) -> str:
    value = str(data.get(key) or "").strip()
    if required and not value:
        raise ValidationError(f"{label or key.replace('_', ' ').title()} is required.")
    return value


def _unique(session: Session, model, column, value: str, exclude_id: int | None, label: str) -> None:
    q = select(func.count(model.id)).where(func.lower(column) == value.lower())
    if exclude_id:
        q = q.where(model.id != exclude_id)
    if session.scalar(q):
        raise ValidationError(f"{label} '{value}' is already in use.")


def _apply(obj, data: dict[str, Any], fields: list[str]) -> list[str]:
    changed = []
    for f in fields:
        if f in data and getattr(obj, f) != data[f]:
            changed.append(f)
            setattr(obj, f, data[f])
    return changed


def _search(query, model, text: str, columns):
    if text:
        like = f"%{text.strip().lower()}%"
        query = query.where(or_(*[func.lower(c).like(like) for c in columns]))
    return query


# --- Products ---------------------------------------------------------------

PRODUCT_TEXT_FIELDS = ["sku", "name", "generic_name", "strength", "dosage_form", "pack_size",
                       "unit", "category", "manufacturer", "storage_conditions"]


def list_products(session: Session, user: CurrentUser, search: str = "",
                  include_inactive: bool = False) -> list[Product]:
    require(user, Perm.VIEW_PRODUCTS)
    q = select(Product).order_by(Product.name, Product.strength)
    if not include_inactive:
        q = q.where(Product.active.is_(True))
    q = _search(q, Product, search, [Product.sku, Product.name, Product.generic_name,
                                    Product.category, Product.manufacturer])
    return list(session.scalars(q))


def save_product(session: Session, user: CurrentUser, data: dict, product_id: int | None = None) -> Product:
    require(user, Perm.EDIT_PRODUCTS)
    clean: dict[str, Any] = {f: _text(data, f) for f in PRODUCT_TEXT_FIELDS if f in data}
    clean["sku"] = _text(data, "sku", True, "SKU / Product code").upper()
    clean["name"] = _text(data, "name", True, "Product name")
    clean["unit"] = clean.get("unit") or "Box"
    for f in ("sell_price", "cost_price", "tax_rate"):
        if f in data:
            v = to_decimal(data[f], f.replace("_", " "))
            if v < 0:
                raise ValidationError(f"{f.replace('_', ' ').capitalize()} cannot be negative.")
            clean[f] = v
    if clean.get("tax_rate", Decimal(0)) > 100:
        raise ValidationError("Tax rate cannot exceed 100%.")
    if "reorder_level" in data:
        try:
            clean["reorder_level"] = max(int(data["reorder_level"] or 0), 0)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Reorder level must be a whole number.") from exc
    if "active" in data:
        clean["active"] = bool(data["active"])
    _unique(session, Product, Product.sku, clean["sku"], product_id, "SKU")

    if product_id:
        product = get_or_404(session, Product, product_id)
        changed = _apply(product, clean, list(clean))
        audit(session, user, "update", "product", product.id, ", ".join(changed))
    else:
        product = Product(**clean)
        session.add(product)
        session.flush()
        audit(session, user, "create", "product", product.id, product.sku)
    return product


# --- Customers --------------------------------------------------------------

CUSTOMER_TEXT_FIELDS = ["code", "name", "customer_type", "contact_person", "phone", "email",
                        "billing_address", "delivery_address", "tax_id"]
INVOICE_LANGUAGES = {"en": "English", "my": "Burmese (မြန်မာ)"}


def list_customers(session: Session, user: CurrentUser, search: str = "",
                   include_inactive: bool = False) -> list[Customer]:
    require(user, Perm.VIEW_CUSTOMERS)
    q = select(Customer).order_by(Customer.name)
    if not include_inactive:
        q = q.where(Customer.active.is_(True))
    q = _search(q, Customer, search, [Customer.code, Customer.name, Customer.contact_person,
                                     Customer.phone])
    return list(session.scalars(q))


def save_customer(session: Session, user: CurrentUser, data: dict, customer_id: int | None = None) -> Customer:
    require(user, Perm.EDIT_CUSTOMERS)
    clean: dict[str, Any] = {f: _text(data, f) for f in CUSTOMER_TEXT_FIELDS if f in data}
    clean["code"] = _text(data, "code", True, "Customer code").upper()
    clean["name"] = _text(data, "name", True, "Customer name")
    if "payment_terms_days" in data:
        raw = str(data["payment_terms_days"] or "").strip()
        try:
            clean["payment_terms_days"] = int(raw) if raw else None
        except ValueError as exc:
            raise ValidationError("Payment terms must be a whole number of days.") from exc
        if clean["payment_terms_days"] is not None and clean["payment_terms_days"] < 0:
            raise ValidationError("Payment terms cannot be negative.")
    if "credit_limit" in data:
        clean["credit_limit"] = to_decimal(data["credit_limit"], "Credit limit")
        if clean["credit_limit"] < 0:
            raise ValidationError("Credit limit cannot be negative.")
    if "invoice_language" in data:
        lang = data["invoice_language"] or "en"
        if lang not in INVOICE_LANGUAGES:
            raise ValidationError("Unknown invoice language.")
        clean["invoice_language"] = lang
    if "active" in data:
        clean["active"] = bool(data["active"])
    _unique(session, Customer, Customer.code, clean["code"], customer_id, "Customer code")
    if customer_id:
        customer = get_or_404(session, Customer, customer_id)
        changed = _apply(customer, clean, list(clean))
        audit(session, user, "update", "customer", customer.id, ", ".join(changed))
    else:
        customer = Customer(**clean)
        session.add(customer)
        session.flush()
        audit(session, user, "create", "customer", customer.id, customer.code)
    return customer


# --- Suppliers --------------------------------------------------------------

SUPPLIER_TEXT_FIELDS = ["code", "name", "contact_person", "phone", "email", "address"]


def list_suppliers(session: Session, user: CurrentUser, search: str = "",
                   include_inactive: bool = False) -> list[Supplier]:
    require(user, Perm.VIEW_SUPPLIERS)
    q = select(Supplier).order_by(Supplier.name)
    if not include_inactive:
        q = q.where(Supplier.active.is_(True))
    q = _search(q, Supplier, search, [Supplier.code, Supplier.name, Supplier.contact_person])
    return list(session.scalars(q))


def save_supplier(session: Session, user: CurrentUser, data: dict, supplier_id: int | None = None) -> Supplier:
    require(user, Perm.EDIT_SUPPLIERS)
    clean: dict[str, Any] = {f: _text(data, f) for f in SUPPLIER_TEXT_FIELDS if f in data}
    clean["code"] = _text(data, "code", True, "Supplier code").upper()
    clean["name"] = _text(data, "name", True, "Supplier name")
    if "active" in data:
        clean["active"] = bool(data["active"])
    _unique(session, Supplier, Supplier.code, clean["code"], supplier_id, "Supplier code")
    if supplier_id:
        supplier = get_or_404(session, Supplier, supplier_id)
        changed = _apply(supplier, clean, list(clean))
        audit(session, user, "update", "supplier", supplier.id, ", ".join(changed))
    else:
        supplier = Supplier(**clean)
        session.add(supplier)
        session.flush()
        audit(session, user, "create", "supplier", supplier.id, supplier.code)
    return supplier


# --- Warehouses -------------------------------------------------------------

def list_warehouses(session: Session, include_inactive: bool = False) -> list[Warehouse]:
    q = select(Warehouse).order_by(Warehouse.is_official.desc(), Warehouse.code)
    if not include_inactive:
        q = q.where(Warehouse.active.is_(True))
    return list(session.scalars(q))


def save_warehouse(session: Session, user: CurrentUser, data: dict, warehouse_id: int | None = None) -> Warehouse:
    require(user, Perm.EDIT_WAREHOUSES)
    clean: dict[str, Any] = {
        "code": _text(data, "code", True, "Warehouse code").upper(),
        "name": _text(data, "name", True, "Warehouse name"),
        "address": _text(data, "address"),
    }
    if "active" in data:
        clean["active"] = bool(data["active"])
    if "is_official" in data:
        clean["is_official"] = bool(data["is_official"])
    _unique(session, Warehouse, Warehouse.code, clean["code"], warehouse_id, "Warehouse code")
    existing_official = session.scalars(select(Warehouse).where(Warehouse.is_official.is_(True))).first()
    if warehouse_id:
        wh = get_or_404(session, Warehouse, warehouse_id)
        was_official = wh.is_official
    else:
        wh, was_official = None, False
        if existing_official is None:
            clean["is_official"] = True   # the first warehouse is always the official one
    official = clean.get("is_official", was_official)
    if official and clean.get("active") is False:
        raise ValidationError("The official warehouse cannot be made inactive. "
                              "Mark another warehouse as official first.")
    if was_official and not official:
        raise ValidationError("There must be one official warehouse. To change it, edit the "
                              "other warehouse and tick 'Official warehouse'.")
    if official and existing_official is not None and existing_official is not wh:
        existing_official.is_official = False      # only one official warehouse at a time
        session.flush()
        audit(session, user, "update", "warehouse", existing_official.id, "no longer official")
    if wh is not None:
        changed = _apply(wh, clean, list(clean))
        audit(session, user, "update", "warehouse", wh.id, ", ".join(changed))
    else:
        wh = Warehouse(**clean)
        session.add(wh)
        session.flush()
        audit(session, user, "create", "warehouse", wh.id, wh.code)
    return wh


def official_warehouse(session: Session) -> Warehouse | None:
    return session.scalars(select(Warehouse).where(Warehouse.is_official.is_(True))).first()


# --- Departments ------------------------------------------------------------

def save_department(session: Session, user: CurrentUser, data: dict,
                    department_id: int | None = None) -> Department:
    require(user, Perm.EDIT_DEPARTMENTS)
    clean: dict[str, Any] = {"code": _text(data, "code", True, "Department code").upper(),
                             "name": _text(data, "name", True, "Department name")}
    if "active" in data:
        clean["active"] = bool(data["active"])
    _unique(session, Department, Department.code, clean["code"], department_id, "Department code")
    if department_id:
        dept = get_or_404(session, Department, department_id)
        changed = _apply(dept, clean, list(clean))
        audit(session, user, "update", "department", dept.id, ", ".join(changed))
    else:
        dept = Department(**clean)
        session.add(dept)
        session.flush()
        audit(session, user, "create", "department", dept.id, dept.code)
    return dept


# --- Company settings -------------------------------------------------------

SETTINGS_TEXT_FIELDS = ["company_name", "address", "address_my", "phone", "email", "website", "registration_no",
                        "tax_id", "bank_details", "invoice_footer", "currency_code"]
SETTINGS_INT_FIELDS = ["payment_terms_days", "currency_decimals", "expiry_warning_days",
                       "min_shelf_life_days", "max_sales_discount_pct"]


def save_settings(session: Session, user: CurrentUser, data: dict) -> CompanySettings:
    require(user, Perm.MANAGE_SETTINGS)
    settings = get_settings(session)
    for f in SETTINGS_TEXT_FIELDS:
        if f in data:
            setattr(settings, f, str(data[f] or "").strip())
    if not settings.company_name:
        raise ValidationError("Company name is required.")
    for f in SETTINGS_INT_FIELDS:
        if f in data:
            try:
                v = int(data[f])
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"{f.replace('_', ' ').capitalize()} must be a whole number.") from exc
            if v < 0:
                raise ValidationError(f"{f.replace('_', ' ').capitalize()} cannot be negative.")
            setattr(settings, f, v)
    if settings.max_sales_discount_pct > 100:
        raise ValidationError("The Sales staff discount limit must be between 0 and 100%.")
    if settings.currency_decimals > 2:
        raise ValidationError("Currency decimals must be 0, 1 or 2 (amounts are stored to 2 decimals).")
    if "default_tax_rate" in data:
        settings.default_tax_rate = to_decimal(data["default_tax_rate"], "Default tax rate")
    if "logo_png" in data:
        settings.logo_png = data["logo_png"] or None
    if "mmqr_png" in data:
        settings.mmqr_png = data["mmqr_png"] or None
    audit(session, user, "update", "settings", settings.id)
    return settings
