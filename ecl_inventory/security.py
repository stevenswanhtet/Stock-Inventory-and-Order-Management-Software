"""Roles, permissions and password hashing."""
from __future__ import annotations

import enum
import hashlib
import hmac
import secrets
from dataclasses import dataclass


class Role(str, enum.Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    SALES = "sales"
    WAREHOUSE = "warehouse"

    @property
    def label(self) -> str:
        return {
            Role.ADMIN: "Admin",
            Role.MANAGER: "Manager",
            Role.SALES: "Sales / Order staff",
            Role.WAREHOUSE: "Warehouse / Inventory staff",
        }[self]


class Perm(str, enum.Enum):
    # Administration
    MANAGE_USERS = "manage_users"
    MANAGE_SETTINGS = "manage_settings"
    # Master data
    VIEW_PRODUCTS = "view_products"
    EDIT_PRODUCTS = "edit_products"
    VIEW_PRICES = "view_prices"          # selling prices, costs, invoice values
    VIEW_COSTS = "view_costs"            # purchase cost / stock valuation
    VIEW_CUSTOMERS = "view_customers"
    EDIT_CUSTOMERS = "edit_customers"
    VIEW_SUPPLIERS = "view_suppliers"
    EDIT_SUPPLIERS = "edit_suppliers"
    EDIT_WAREHOUSES = "edit_warehouses"
    EDIT_DEPARTMENTS = "edit_departments"
    # Stock
    VIEW_STOCK = "view_stock"
    ADJUST_STOCK = "adjust_stock"
    TRANSFER_STOCK = "transfer_stock"
    # Purchasing
    VIEW_PURCHASE_ORDERS = "view_purchase_orders"
    CREATE_PURCHASE_ORDERS = "create_purchase_orders"
    APPROVE_PURCHASE_ORDERS = "approve_purchase_orders"
    RECEIVE_GOODS = "receive_goods"
    # Sales
    VIEW_SALES_ORDERS = "view_sales_orders"
    CREATE_SALES_ORDERS = "create_sales_orders"
    APPROVE_SALES_ORDERS = "approve_sales_orders"
    PICK_DISPATCH = "pick_dispatch"
    # Invoicing
    VIEW_INVOICES = "view_invoices"
    CREATE_INVOICES = "create_invoices"
    RECORD_PAYMENTS = "record_payments"
    CANCEL_INVOICES = "cancel_invoices"      # cancel an unpaid invoice issued by mistake
    QUICK_INVOICE = "quick_invoice"          # invoice + deduct stock in one step
    # Reports
    VIEW_STOCK_REPORTS = "view_stock_reports"
    VIEW_FINANCIAL_REPORTS = "view_financial_reports"
    VIEW_AUDIT_LOG = "view_audit_log"
    VIEW_SALES_PERFORMANCE = "view_sales_performance"   # own figures unless VIEW_ALL_SALES
    VIEW_ALL_SALES = "view_all_sales"                   # every salesperson's figures
    USE_DASHBOARD_APP = "use_dashboard_app"             # separate read-only EOS Dashboard app


_ALL = frozenset(Perm)

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.ADMIN: _ALL,
    Role.MANAGER: _ALL - {Perm.MANAGE_USERS, Perm.MANAGE_SETTINGS},
    Role.SALES: frozenset({
        Perm.VIEW_PRODUCTS, Perm.VIEW_PRICES,
        Perm.VIEW_CUSTOMERS, Perm.EDIT_CUSTOMERS,
        Perm.VIEW_STOCK,
        Perm.VIEW_SALES_ORDERS, Perm.CREATE_SALES_ORDERS,
        Perm.VIEW_INVOICES, Perm.CREATE_INVOICES, Perm.RECORD_PAYMENTS, Perm.QUICK_INVOICE,
        Perm.VIEW_STOCK_REPORTS, Perm.VIEW_SALES_PERFORMANCE,
    }),
    Role.WAREHOUSE: frozenset({
        Perm.VIEW_PRODUCTS,
        Perm.VIEW_SUPPLIERS,
        Perm.VIEW_STOCK, Perm.ADJUST_STOCK, Perm.TRANSFER_STOCK,
        Perm.VIEW_PURCHASE_ORDERS, Perm.RECEIVE_GOODS,
        Perm.VIEW_SALES_ORDERS, Perm.PICK_DISPATCH,
        Perm.VIEW_STOCK_REPORTS,
    }),
}


@dataclass(frozen=True)
class CurrentUser:
    """Lightweight, session-independent view of the logged-in user."""

    id: int
    username: str
    full_name: str
    role: Role
    department_id: int | None = None     # Sales staff see their own department's sales

    def can(self, perm: Perm) -> bool:
        return perm in ROLE_PERMISSIONS[self.role]

    @property
    def sees_all_sales(self) -> bool:
        return self.can(Perm.VIEW_ALL_SALES)


# --- Password hashing (scrypt, standard library only) -----------------------

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
            n=int(n), r=int(r), p=int(p), dklen=len(digest_hex) // 2,
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False
