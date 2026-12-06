"""Two users approving competing orders at the same moment (PostgreSQL only)."""
import os
import threading
import time

import pytest

from ecl_inventory import db
from ecl_inventory.services import sales
from ecl_inventory.services.common import InsufficientStock
from ecl_inventory.services.sales import SOLineInput

from .conftest import stock

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs PostgreSQL (set TEST_DATABASE_URL)")


def test_simultaneous_approvals_do_not_oversell(world):
    w = world
    stock(w["pcm"], w["ygn"], "B1", 200, 10)
    ids = []
    for _ in range(2):
        with db.session_scope() as s:
            ids.append(sales.save_order(s, w["sales"], customer_id=w["cust"], warehouse_id=w["ygn"],
                                        lines=[SOLineInput(w["pcm"], 7)]).id)
    results: dict[int, str] = {}

    def approve(order_id: int, hold: float):
        try:
            with db.session_scope() as s:
                sales.approve_order(s, w["manager"], order_id)
                time.sleep(hold)          # keep the row locks while the other user tries
            results[order_id] = "ok"
        except InsufficientStock:
            results[order_id] = "insufficient"

    t1 = threading.Thread(target=approve, args=(ids[0], 1.0))
    t2 = threading.Thread(target=approve, args=(ids[1], 0))
    t1.start()
    time.sleep(0.3)
    t2.start()
    t1.join()
    t2.join()
    assert sorted(results.values()) == ["insufficient", "ok"]
