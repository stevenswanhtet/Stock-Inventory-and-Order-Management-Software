"""EOS Dashboard web app (draft): a read-only phone dashboard for Managers and Admins.

Phones talk only to this server; only the server holds the database connection.

    ECL_DATABASE_URL=...  ECL_WEB_SECRET=<long random text>  uvicorn webapp.server:app
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select

from ecl_inventory import db
from ecl_inventory.config import get_database_url
from ecl_inventory.live import normalise_url
from ecl_inventory.models import User
from ecl_inventory.security import CurrentUser, Perm, verify_password
from ecl_inventory.services import analytics, explore, sales, users
from ecl_inventory.services.common import NotFound, PermissionDenied, audit

SECRET = os.environ.get("ECL_WEB_SECRET", "").encode()
TOKEN_DAYS = 30
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="EOS Dashboard", docs_url=None, redoc_url=None)
# Accepts the plain postgresql:// string a provider shows. Sign-in records logins, so not read-only.
db.init_engine(normalise_url(get_database_url()))


def _sign(data: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.new(SECRET, data, hashlib.sha256).digest()).decode()


def _pw_tag(password_hash: str) -> str:
    """Changes whenever the password changes, so a reset signs every phone out."""
    return _sign(password_hash.encode())[:16]


def make_token(user_id: int, password_hash: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": user_id, "p": _pw_tag(password_hash),
                                                "e": int(time.time()) + TOKEN_DAYS * 86400}).encode())
    return f"{body.decode()}.{_sign(body)}"


# Wrong passwords on this public page only pause sign-in for that name; they never lock the
# account in the desktop app (anyone on the internet could do that to the Admin).
FAIL_LIMIT, FAIL_WINDOW = 5, 15 * 60
_fails: dict[tuple[str, str], list[float]] = {}


def _too_many(*keys: tuple[str, str], limits=(FAIL_LIMIT, 4 * FAIL_LIMIT)) -> bool:
    now = time.time()
    if len(_fails) > 10_000:  # forget stale entries so memory cannot grow without end
        for k in [k for k, v in _fails.items() if not v or now - v[-1] > FAIL_WINDOW]:
            del _fails[k]
    blocked = False
    for key, limit in zip(keys, limits, strict=True):
        _fails[key] = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW]
        blocked = blocked or len(_fails[key]) >= limit
    return blocked


def current(authorization: str = Header("")) -> CurrentUser:
    """Every request re-checks the user: disabled, locked or demoted users are cut off at once."""
    try:
        body, sig = authorization.removeprefix("Bearer ").split(".")
        if not SECRET or not hmac.compare_digest(sig, _sign(body.encode())):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(body))
        if data["e"] < time.time():
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Please sign in again.") from None
    with db.session_scope() as s:
        u = s.get(User, data.get("u")) if isinstance(data.get("u"), int) else None
        if (u is None or not u.active or users.is_locked(u) or u.must_change_password
                or not hmac.compare_digest(str(data.get("p", "")), _pw_tag(u.password_hash))):
            raise HTTPException(401, "Please sign in again.")
        cu = users.to_current(u)
    if not cu.can(Perm.USE_DASHBOARD_APP):
        raise HTTPException(403, "The EOS Dashboard is for Managers and Admins.")
    return cu


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: Login, request: Request):
    if not SECRET:
        raise HTTPException(500, "Server not configured (ECL_WEB_SECRET).")
    name = body.username.strip().lower()
    # Cloud Run adds the real address at the END of X-Forwarded-For; earlier parts can be faked.
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "")
    key, any_ip = (ip.split(",")[-1].strip(), name), ("*", name)
    if _too_many(key, any_ip):
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes and try again.")
    with db.session_scope() as s:
        u = s.scalars(select(User).where(func.lower(User.username) == name)).first()
        if u is None or not verify_password(body.password, u.password_hash):
            _fails[key].append(time.time())
            _fails[any_ip].append(time.time())
            raise HTTPException(401, "Incorrect username or password.")
        if not u.active or users.is_locked(u):
            raise HTTPException(401, "This account is disabled or locked. Ask an Admin.")
        cu = users.to_current(u)
        if not cu.can(Perm.USE_DASHBOARD_APP):
            raise HTTPException(403, "The EOS Dashboard is for Managers and Admins.")
        if u.must_change_password:
            raise HTTPException(403, "Please sign in to the desktop app once and choose your own "
                                     "password, then sign in here.")
        _fails.pop(key, None)
        audit(s, cu, "login", "user", u.id, "EOS Dashboard web app")
        token = make_token(u.id, u.password_hash)
    return {"token": token, "name": cu.full_name}


def _n(x):
    return None if x is None else float(x)


@app.get("/api/overview")
def overview(period: str = "this_month", dept: int | None = None, sp: int | None = None,
             u: CurrentUser = Depends(current)):
    with db.session_scope() as s:
        m = analytics.meeting_data(s, u, period, department_id=dept, salesperson_id=sp)
    monthly = [sum(v[i] for v in m.monthly.values()) for i in range(len(m.months))]
    return {"period": m.period.label, "currency": m.currency, "sales": _n(m.net_sales),
            "change_pct": m.change_pct, "margin": _n(m.gross_margin), "margin_pct": m.margin_pct,
            "invoices": m.invoice_count, "outstanding": _n(m.outstanding), "overdue": _n(m.overdue),
            "overdue_count": m.overdue_count, "months": m.months, "monthly": [_n(x) for x in monthly],
            "expiring_batches": m.expiring_batches,
            "expiring": [{"product": e.product, "batch": e.batch_no, "warehouse": e.warehouse,
                          "qty": e.quantity, "days": e.days_left} for e in m.expiring[:10]]}


@app.get("/api/breakdown/{dim}")
def breakdown(dim: str, period: str = "this_month", dept: int | None = None, sp: int | None = None,
              u: CurrentUser = Depends(current)):
    if dim not in explore.DIMS:
        raise HTTPException(404)
    with db.session_scope() as s:
        b = explore.breakdown(s, u, dim, period, department_id=dept, salesperson_id=sp)
    return {"currency": b.currency, "total": _n(b.total.net),
            "rows": [{"id": r.id, "name": r.name, "net": _n(r.net), "share": r.share, "change_pct": r.change_pct,
                      "margin_pct": r.margin_pct, "qty": r.qty, "outstanding": _n(r.outstanding),
                      "overdue": _n(r.overdue)} for r in b.rows[:50]]}


@app.get("/api/filters")
def filters(u: CurrentUser = Depends(current)):
    with db.session_scope() as s:
        depts = [{"id": d.id, "name": d.name} for d in sales.list_departments(s)]
        reps = [{"id": r.id, "name": r.full_name, "dept": r.department_id} for r in sales.list_salespeople(s)]
    return {"departments": depts, "salespeople": reps}


@app.get("/api/detail/{dim}/{key}")
def detail(dim: str, key: str, period: str = "this_month", dept: int | None = None, sp: int | None = None,
           u: CurrentUser = Depends(current)):
    """One salesperson / product / customer / department; key "none" is Unassigned."""
    if dim not in explore.DIMS:
        raise HTTPException(404)
    try:
        k = None if key == "none" else int(key)
        with db.session_scope() as s:
            d = explore.detail(s, u, dim, k, period, department_id=dept, salesperson_id=sp)
    except (ValueError, NotFound):
        raise HTTPException(404, "Not found.") from None
    except PermissionDenied as exc:
        raise HTTPException(403, str(exc)) from None
    r = d.row
    change = float((r.net - r.prev) / r.prev * 100) if r.prev else None
    return {"name": d.name, "info": d.info, "period": d.period.label, "currency": d.currency,
            "net": _n(r.net), "change_pct": change, "qty": r.qty, "invoice_count": len(r.invoices),
            "margin": _n(r.margin), "margin_pct": float(r.margin / r.net * 100) if r.margin is not None and r.net else None,
            "outstanding": _n(r.outstanding), "overdue": _n(r.overdue),
            "months": d.months, "trend": [_n(x) for x in d.trend],
            "splits": {k2: [{"id": i, "name": n, "net": _n(v)} for i, n, v in rows[:5]] for k2, rows in d.splits.items()},
            "ageing": [{"label": a, "amount": _n(v)} for a, v in d.ageing if v],
            "invoices": [{"number": i.number, "date": i.date.strftime("%d %b"), "customer": i.customer,
                          "net": _n(i.net), "balance": _n(i.balance), "status": i.status} for i in d.invoices[:20]],
            "invoices_more": max(len(d.invoices) - 20, 0),
            "stock": [{"warehouse": x.warehouse, "batch": x.batch_no, "expiry": x.expiry.strftime("%d %b %Y"),
                       "qty": x.qty} for x in d.stock]}


@app.get("/api/stock")
def stock(u: CurrentUser = Depends(current)):
    with db.session_scope() as s:
        rows, costs, cur, days = explore.warehouses(s, u)
    return {"currency": cur, "warning_days": days,
            "rows": [{"id": r.id, "name": r.name, "products": r.products, "units": r.units, "value": _n(r.value),
                      "expiring": r.expiring_batches, "expired": r.expired_batches} for r in rows]}


@app.get("/api/stock/{warehouse_id}")
def stock_detail(warehouse_id: int, u: CurrentUser = Depends(current)):
    try:
        with db.session_scope() as s:
            d = explore.warehouse_detail(s, u, warehouse_id)
    except NotFound:
        raise HTTPException(404, "Warehouse not found.") from None
    soon = analytics.today() + dt.timedelta(days=d.warning_days)
    return {"name": d.name, "info": d.info, "currency": d.currency,
            "rows": [{"name": r.name, "units": r.units, "batches": r.batches, "value": _n(r.value),
                      "expiry": r.nearest_expiry.strftime("%d %b %Y") if r.nearest_expiry else None,
                      "expiring": bool(r.nearest_expiry and r.nearest_expiry <= soon)}
                     for r in sorted(d.products, key=lambda r: r.name.lower())]}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
