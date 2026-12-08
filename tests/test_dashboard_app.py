"""Separate dashboard app: who may use it, read-only connection, training data set."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from ecl_inventory import db, seed
from ecl_inventory.security import Perm
from ecl_inventory.services import analytics, explore, users
from ecl_inventory.services.common import get_settings


def test_only_managers_and_admins_use_dashboard_app(world):
    assert world["admin"].can(Perm.USE_DASHBOARD_APP)
    assert world["manager"].can(Perm.USE_DASHBOARD_APP)
    assert not world["sales"].can(Perm.USE_DASHBOARD_APP)
    assert not world["warehouse"].can(Perm.USE_DASHBOARD_APP)


def test_read_only_connection_refuses_writes(world):
    url = str(db.get_engine().url.render_as_string(hide_password=False))
    db.set_read_only()
    try:
        with db.session_scope() as s:       # reading works...
            assert analytics.meeting_data(s, world["manager"], "this_month").show_sales
        with pytest.raises(Exception):     # ...writing does not
            with db.get_engine().begin() as c:
                c.execute(text("UPDATE products SET name = 'x'"))
    finally:
        db.init_engine(url)


def test_training_data_set(engine):
    with db.session_scope() as s:
        admin = seed.bootstrap(s, "admin", "Admin12345")
        seed.load_demo_data(s, admin)
    with db.session_scope() as s:
        assert get_settings(s).training_mode is True
        assert get_settings(s).company_name == "EOS Distribution"
        mgr = users.to_current(users.authenticate(s, "manager", seed.DEMO_PASSWORD))
        d = analytics.meeting_data(s, mgr, "last_12")
        assert set(d.departments) == {"Ri and Co", "Eucalyptus"}
        reps = {r.name for r in explore.breakdown(s, mgr, "salesperson", "last_12").rows if r.net}
        assert reps <= {n for _u, n, _r in seed.DEMO_STAFF} and len(reps) == 4
        assert len(explore.warehouses(s, mgr)[0]) == 5 and d.net_sales > 0
        rep = users.to_current(users.authenticate(s, "rico1", seed.DEMO_PASSWORD))
        assert analytics.meeting_data(s, rep, "last_12").scope_label == "My sales"


def test_opening_stock(world):
    import datetime as dt
    from decimal import Decimal

    from ecl_inventory.models import StockMovement
    from ecl_inventory.services import inventory
    from ecl_inventory.services.common import PermissionDenied, ValidationError
    w = world
    exp = dt.date.today() + dt.timedelta(days=365)
    with db.session_scope() as s:
        lvl = inventory.add_opening_stock(s, w["warehouse"], product_id=w["pcm"], warehouse_id=w["ygn"],
                                          batch_no=" B1 ", expiry_date=exp, quantity=40)
        assert lvl.quantity == 40 and lvl.batch.batch_no == "B1"
        assert lvl.batch.unit_cost == Decimal("600")            # product's standard cost
        assert s.query(StockMovement).one().movement_type == "OPENING"
    for bad in (dict(batch_no="", expiry_date=exp), dict(batch_no="B2", expiry_date=None)):
        with pytest.raises(ValidationError), db.session_scope() as s:
            inventory.add_opening_stock(s, w["manager"], product_id=w["pcm"], warehouse_id=w["ygn"],
                                        quantity=1, **bad)
    with pytest.raises(PermissionDenied), db.session_scope() as s:
        inventory.add_opening_stock(s, w["sales"], product_id=w["pcm"], warehouse_id=w["ygn"],
                                    batch_no="B3", expiry_date=exp, quantity=1)
