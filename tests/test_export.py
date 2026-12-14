"""Admin: export all data to Excel."""
import datetime as dt

import pytest
from openpyxl import load_workbook

from ecl_inventory import db
from ecl_inventory.services import export
from ecl_inventory.services.common import PermissionDenied

from .conftest import stock


def test_export_all_names_not_ids_and_no_passwords(world, tmp_path):
    stock(world["pcm"], world["ygn"], "B1", 400, 50)
    path = tmp_path / "all.xlsx"
    with db.session_scope() as s:
        counts = export.export_all(s, world["admin"], path)
    assert counts["Products"] == 2 and counts["Stock by batch"] == 1
    wb = load_workbook(path, read_only=True)
    assert [t for t, *_ in export.SHEETS] == wb.sheetnames
    head, row = list(wb["Stock by batch"].iter_rows(max_row=2, values_only=True))
    assert head[:3] == ("Id", "Batch", "Warehouse")
    assert row[1].startswith("PCM Paracetamol") and row[2] == "YGN" and row[3] == 50
    users_head = next(wb["Users"].iter_rows(max_row=1, values_only=True))
    assert "Password hash" not in users_head and "Username" in users_head


def test_export_period_limits_dated_sheets_only(world, tmp_path):
    stock(world["pcm"], world["ygn"], "B1", 400, 50)
    future = dt.date.today() + dt.timedelta(days=3650)
    with db.session_scope() as s:
        counts = export.export_all(s, world["admin"], tmp_path / "x.xlsx", future, future)
    assert counts["Products"] == 2 and counts["Stock movements"] == 0 and counts["Audit log"] == 0


@pytest.mark.parametrize("role", ["manager", "sales", "warehouse"])
def test_export_is_admin_only(world, tmp_path, role):
    with db.session_scope() as s, pytest.raises(PermissionDenied):
        export.export_all(s, world[role], tmp_path / "x.xlsx")
