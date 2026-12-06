"""Separate dashboard app: who may use it, read-only connection, training data set."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from ecl_inventory import db, seed
from ecl_inventory.security import Perm
from ecl_inventory.services import analytics, users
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
        reps = {n for n, _v in d.by_salesperson}
        assert reps <= {n for _u, n, _r in seed.DEMO_STAFF} and len(reps) == 4
        assert len(d.stock_by_warehouse) == 5 and d.net_sales > 0
        rep = users.to_current(users.authenticate(s, "rico1", seed.DEMO_PASSWORD))
        assert analytics.meeting_data(s, rep, "last_12").scope_label == "My sales"
