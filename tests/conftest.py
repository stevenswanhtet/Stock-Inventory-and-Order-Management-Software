"""Test fixtures.

Tests run against SQLite by default. Set ``TEST_DATABASE_URL`` to a PostgreSQL
URL to run the same suite against a real server (recommended before release):

    TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/ecl_test pytest
"""
from __future__ import annotations

import datetime as dt
import os

import pytest

from ecl_inventory import db
from ecl_inventory.models import Base
from ecl_inventory.security import Role
from ecl_inventory.services import catalog, inventory, users
from ecl_inventory.seed import bootstrap


@pytest.fixture()
def engine(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    eng = db.init_engine(url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture()
def world(engine):
    """Admin + one user per role, two warehouses, two products, a customer and supplier."""
    with db.session_scope() as s:
        admin = bootstrap(s, "admin", "Admin12345", standard_setup=False)
        out = {"admin": admin}
        # One active department: orders without a department are filed under it.
        out["euc"] = catalog.save_department(s, admin, {"code": "EUC", "name": "Eucalyptus"}).id
        for role in (Role.MANAGER, Role.SALES, Role.WAREHOUSE):
            u = users.create_user(s, admin, username=role.value, full_name=role.label, role=role,
                                  password="Passw0rd1", must_change_password=False)
            out[role.value] = users.to_current(u)
        out["ygn"] = catalog.save_warehouse(s, admin, {"code": "YGN", "name": "Yangon"}).id
        out["mdy"] = catalog.save_warehouse(s, admin, {"code": "MDY", "name": "Mandalay"}).id
        out["pcm"] = catalog.save_product(s, admin, {"sku": "PCM", "name": "Paracetamol",
                                                     "strength": "500 mg", "sell_price": 1000,
                                                     "cost_price": 600, "tax_rate": 0,
                                                     "reorder_level": 10}).id
        out["vitc"] = catalog.save_product(s, admin, {"sku": "VITC", "name": "Vitamin C",
                                                      "sell_price": 2000, "tax_rate": 5}).id
        out["cust"] = catalog.save_customer(s, admin, {"code": "C1", "name": "City Pharmacy",
                                                       "billing_address": "Yangon",
                                                       "payment_terms_days": 30}).id
        out["sup"] = catalog.save_supplier(s, admin, {"code": "S1", "name": "Supplier One"}).id
    return out


def stock(product_id, warehouse_id, batch, days, qty):
    """Put stock on the shelf directly (opening balance)."""
    with db.session_scope() as s:
        lvl = inventory.receive_stock(
            s, None, product_id=product_id, warehouse_id=warehouse_id, batch_no=batch,
            expiry_date=dt.date.today() + dt.timedelta(days=days), quantity=qty,
            movement_type=inventory.MovementType.OPENING)
        return lvl.id
