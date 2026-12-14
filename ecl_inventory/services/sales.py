"""Customer orders: Draft -> Approved -> Picked -> Dispatched -> Invoiced."""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import (
    Allocation,
    Batch,
    Customer,
    Department,
    Invoice,
    OrderAttachment,
    Product,
    SalesOrder,
    SalesOrderLine,
    StockLevel,
    User,
    Warehouse,
    utcnow,
)
from ..security import CurrentUser, Perm, Role
from . import inventory
from .common import (
    ATTACHMENTS_ENABLED,
    LIST_LIMIT,
    InsufficientStock,
    NotFound,
    ValidationError,
    audit,
    get_or_404,
    get_settings,
    next_document_number,
    require,
    round_money,
    to_decimal,
    today,
)


class SOStatus:
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    PICKED = "PICKED"
    DISPATCHED = "DISPATCHED"
    INVOICED = "INVOICED"
    CANCELLED = "CANCELLED"

    ALL = [DRAFT, APPROVED, PICKED, DISPATCHED, INVOICED, CANCELLED]


@dataclass
class SOLineInput:
    product_id: int
    quantity: int
    discount_pct: Decimal | str | int = 0
    unit_price: Decimal | str | None = None   # None = product list price


@dataclass
class LineAmounts:
    gross: Decimal
    discount: Decimal          # line discount (Disc %)
    net: Decimal               # after every discount, before tax
    tax: Decimal
    total: Decimal
    extra: Decimal = Decimal(0)   # share of the whole-order discount (included in ``net``)


# Extra discount on a whole order or invoice, on top of any line discounts.
NO_EXTRA, EXTRA_PCT, EXTRA_AMOUNT = "", "pct", "amount"
DISCOUNT_REASONS = ["Prompt / cash payment", "Bulk / volume order", "Promotion or campaign",
                    "Contract price (hospital / tender)", "Short-expiry stock", "Loyal customer",
                    "Goodwill (complaint, late delivery)", "Rounding off"]


def line_amounts(quantity: int, unit_price: Decimal, discount_pct: Decimal, tax_rate: Decimal,
                 decimals: int) -> LineAmounts:
    gross = round_money(unit_price * quantity, decimals)
    discount = round_money(gross * discount_pct / 100, decimals)
    net = gross - discount
    tax = round_money(net * tax_rate / 100, decimals)
    return LineAmounts(gross, discount, net, tax, net + tax)


def extra_discount_amount(net: Decimal, kind: str, value, decimals: int) -> Decimal:
    """Money value of a whole-order discount on ``net`` (the total after line discounts)."""
    if not kind:
        return Decimal(0)
    v = to_decimal(value or 0, "Extra discount")
    if v < 0:
        raise ValidationError("The extra discount cannot be negative.")
    if kind == EXTRA_PCT:
        if v > 100:
            raise ValidationError("The extra discount must be between 0 and 100%.")
        return round_money(net * v / 100, decimals)
    if kind == EXTRA_AMOUNT:
        v = round_money(v, decimals)
        if v > net:
            raise ValidationError(f"The extra discount ({v:,}) is more than the order is worth "
                                  f"after line discounts ({net:,}).")
        return v
    raise ValidationError("Unknown discount type.")


def price_lines(lines: list[tuple[int, Decimal, Decimal, Decimal]], kind: str, value,
                decimals: int) -> list[LineAmounts]:
    """Amounts for (quantity, unit price, disc %, tax %) lines with a whole-order discount
    shared across the lines in proportion to their value, so tax stays correct per line."""
    base = [line_amounts(q, Decimal(p), Decimal(d), Decimal(t), decimals) for q, p, d, t in lines]
    total_net = sum((a.net for a in base), Decimal(0))
    extra = extra_discount_amount(total_net, kind, value, decimals)
    if not extra:
        return base
    out = []
    left = extra
    last = max(range(len(base)), key=lambda i: base[i].net)
    for a in base:
        share = round_money(extra * a.net / total_net, decimals) if total_net else Decimal(0)
        share = min(share, left, a.net)
        left -= share
        out.append([a, share])
    out[last][1] += left                                  # rounding remainder
    result = []
    for (a, share), (_q, _p, _d, t) in zip(out, lines):
        net = a.net - share
        tax = round_money(net * Decimal(t) / 100, decimals)
        result.append(LineAmounts(a.gross, a.discount, net, tax, net + tax, share))
    return result


def sum_amounts(amounts: list[LineAmounts]) -> LineAmounts:
    z = Decimal(0)
    return LineAmounts(sum((t.gross for t in amounts), z), sum((t.discount for t in amounts), z),
                       sum((t.net for t in amounts), z), sum((t.tax for t in amounts), z),
                       sum((t.total for t in amounts), z), sum((t.extra for t in amounts), z))


def order_totals(order: SalesOrder, decimals: int) -> LineAmounts:
    return sum_amounts(price_lines(
        [(l.quantity, l.unit_price, l.discount_pct, l.tax_rate) for l in order.lines],
        order.extra_discount_type, order.extra_discount_value, decimals))


def check_discount_limit(session: Session, user: CurrentUser, totals: LineAmounts) -> None:
    """Sales staff may give at most the company's limit; managers and admins any discount."""
    if user.can(Perm.APPROVE_SALES_ORDERS) or not totals.gross:
        return
    limit = get_settings(session).max_sales_discount_pct
    given = (totals.discount + totals.extra) / totals.gross * 100
    if given > limit + Decimal("0.005"):
        raise ValidationError(f"The discounts come to {given:.1f}% of the order value. Sales staff can "
                              f"give up to {limit}%; ask a manager to enter a larger discount.")


SALES_ROLES = (Role.SALES.value, Role.MANAGER.value, Role.ADMIN.value)


def list_salespeople(session: Session, include_inactive: bool = False) -> list[User]:
    """Users who can be credited with a sale."""
    q = select(User).where(User.role.in_(SALES_ROLES)).order_by(User.full_name)
    if not include_inactive:
        q = q.where(User.active.is_(True))
    return list(session.scalars(q))


def list_departments(session: Session, include_inactive: bool = False) -> list[Department]:
    q = select(Department).order_by(Department.name)
    if not include_inactive:
        q = q.where(Department.active.is_(True))
    return list(session.scalars(q))


def resolve_salesperson(session: Session, user: CurrentUser, salesperson_id: int | None) -> int:
    """Sales staff always credit themselves; managers may credit any salesperson."""
    if salesperson_id is None or salesperson_id == user.id:
        return user.id
    if not user.can(Perm.VIEW_ALL_SALES):
        raise ValidationError("You can only record sales under your own name.")
    sp = get_or_404(session, User, salesperson_id)
    if not sp.active or sp.role not in SALES_ROLES:
        raise ValidationError(f"{sp.full_name} cannot be credited with sales.")
    return sp.id


def resolve_department(session: Session, department_id: int | None,
                       user: CurrentUser | None = None) -> int:
    if user is not None and user.role == Role.SALES and user.department_id:
        # Sales staff always sell for their own department.
        department_id = user.department_id
    if department_id is None:
        active = list_departments(session)
        if len(active) == 1:
            return active[0].id
        raise ValidationError("Choose the department this sale belongs to.")
    dept = get_or_404(session, Department, department_id)
    if not dept.active:
        raise ValidationError(f"Department {dept.name} is inactive.")
    return dept.id


def visible_to(user: CurrentUser, model):
    """Condition limiting orders / invoices to those the user may see.

    Managers and Admins see everything. Sales staff see their own department's sales (all
    salespeople), plus anything they sold or entered themselves. Others (warehouse) see all
    orders, as they pick and dispatch them."""
    from sqlalchemy import or_, true
    if user.sees_all_sales or user.role != Role.SALES:
        return true()
    own = [model.salesperson_id == user.id, model.created_by_id == user.id]
    if user.department_id:
        own.append(model.department_id == user.department_id)
    return or_(*own)


def check_visible(user: CurrentUser, obj) -> None:
    if user.sees_all_sales or user.role != Role.SALES:
        return
    if user.id in (obj.salesperson_id, obj.created_by_id) or (
            user.department_id and obj.department_id == user.department_id):
        return
    raise NotFound("This record belongs to another department.")


def list_orders(session: Session, user: CurrentUser, status: str | None = None,
                search: str = "", department_id: int | None = None,
                salesperson_id: int | None = None, limit: int | None = LIST_LIMIT) -> list[SalesOrder]:
    require(user, Perm.VIEW_SALES_ORDERS)
    q = (select(SalesOrder)
         .options(selectinload(SalesOrder.lines), selectinload(SalesOrder.customer),
                  selectinload(SalesOrder.warehouse), selectinload(SalesOrder.created_by),
                  selectinload(SalesOrder.salesperson), selectinload(SalesOrder.department),
                  selectinload(SalesOrder.invoice).selectinload(Invoice.payments))
         .where(visible_to(user, SalesOrder))
         .order_by(SalesOrder.id.desc()))
    if ATTACHMENTS_ENABLED:
        q = q.options(selectinload(SalesOrder.attachments))
    if department_id:
        q = q.where(SalesOrder.department_id == department_id)
    if salesperson_id:
        q = q.where(SalesOrder.salesperson_id == salesperson_id)
    if status:
        q = q.where(SalesOrder.status == status)
    if search:
        like = f"%{search.strip().lower()}%"
        q = q.join(SalesOrder.customer).where(
            (SalesOrder.number.ilike(like)) | (Customer.name.ilike(like))
            | (SalesOrder.customer_ref.ilike(like)))
    if limit:
        q = q.limit(limit)
    return list(session.scalars(q))


def save_order(session: Session, user: CurrentUser, *, customer_id: int, warehouse_id: int,
               lines: list[SOLineInput], customer_ref: str = "", delivery_address: str = "",
               notes: str = "", order_id: int | None = None, department_id: int | None = None,
               salesperson_id: int | None = None, extra_discount_type: str = NO_EXTRA,
               extra_discount_value=0, discount_reason: str = "") -> SalesOrder:
    require(user, Perm.CREATE_SALES_ORDERS)
    department_id = resolve_department(session, department_id, user)
    salesperson_id = resolve_salesperson(session, user, salesperson_id)
    customer = get_or_404(session, Customer, customer_id)
    if not customer.active:
        raise ValidationError(f"Customer {customer.name} is inactive.")
    wh = get_or_404(session, Warehouse, warehouse_id)
    if not wh.active:
        raise ValidationError(f"Warehouse {wh.code} is inactive.")
    if not lines:
        raise ValidationError("Add at least one product line.")
    can_override_price = user.can(Perm.EDIT_PRODUCTS)

    if order_id:
        order = get_or_404(session, SalesOrder, order_id, lock=True)
        if order.status != SOStatus.DRAFT:
            raise ValidationError("Only draft orders can be edited.")
        if order.created_by_id != user.id and not user.can(Perm.APPROVE_SALES_ORDERS):
            raise ValidationError("You can only edit orders you created.")
        order.lines.clear()
        session.flush()
    else:
        order = SalesOrder(number=next_document_number(session, "SO"), order_date=today(),
                           created_by_id=user.id, status=SOStatus.DRAFT,
                           customer_id=customer.id, warehouse_id=wh.id,
                           department_id=department_id, salesperson_id=salesperson_id)
        session.add(order)

    seen = set()
    for ln in lines:
        product = get_or_404(session, Product, ln.product_id)
        if not product.active:
            raise ValidationError(f"{product.name} is inactive and cannot be ordered.")
        if product.id in seen:
            raise ValidationError(f"{product.name} appears more than once. Combine the lines.")
        seen.add(product.id)
        try:
            qty = int(ln.quantity)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Quantities must be whole numbers.") from exc
        if qty <= 0:
            raise ValidationError(f"Quantity for {product.name} must be greater than zero.")
        disc = to_decimal(ln.discount_pct, "Discount")
        if not 0 <= disc <= 100:
            raise ValidationError("Discount must be between 0 and 100%.")
        price = product.sell_price
        if ln.unit_price is not None and can_override_price:
            price = to_decimal(ln.unit_price, "Unit price")
            if price < 0:
                raise ValidationError("Unit price cannot be negative.")
        order.lines.append(SalesOrderLine(product_id=product.id, quantity=qty, unit_price=price,
                                          discount_pct=disc, tax_rate=product.tax_rate))
    order.customer_id = customer.id
    order.warehouse_id = wh.id
    order.department_id = department_id
    order.salesperson_id = salesperson_id
    order.customer_ref = customer_ref.strip()
    order.delivery_address = delivery_address.strip() or customer.delivery_address or customer.billing_address
    order.notes = notes.strip()
    set_extra_discount(session, user, order, extra_discount_type, extra_discount_value, discount_reason)
    session.flush()
    audit(session, user, "update" if order_id else "create", "sales_order", order.id, order.number)
    return order


def set_extra_discount(session: Session, user: CurrentUser, order: SalesOrder, kind: str, value,
                       reason: str) -> LineAmounts:
    """Record the whole-order discount, check it is valid and within the user's limit."""
    kind = kind or NO_EXTRA
    value = to_decimal(value or 0, "Extra discount")
    if not value:
        kind = NO_EXTRA
    order.extra_discount_type = kind
    order.extra_discount_value = value if kind else Decimal(0)
    order.discount_reason = (reason or "").strip()[:120] if kind or any(
        l.discount_pct for l in order.lines) else ""
    totals = order_totals(order, get_settings(session).currency_decimals)
    check_discount_limit(session, user, totals)
    return totals


def approve_order(session: Session, user: CurrentUser, order_id: int) -> SalesOrder:
    """Approve a draft and reserve stock batch-by-batch (first expiry, first out)."""
    require(user, Perm.APPROVE_SALES_ORDERS)
    return _approve(session, user, get_or_404(session, SalesOrder, order_id, lock=True))


def _approve(session: Session, user: CurrentUser, order: SalesOrder) -> SalesOrder:
    if order.status != SOStatus.DRAFT:
        raise ValidationError(f"{order.number} is {order.status.lower()}, not a draft.")
    if not order.customer.active:
        raise ValidationError(f"Customer {order.customer.name} is inactive.")
    for line in order.lines:
        for level, qty in inventory.allocate_fefo(session, line.product_id, order.warehouse_id,
                                                  line.quantity):
            line.allocations.append(Allocation(stock_level_id=level.id, quantity=qty))
    order.status = SOStatus.APPROVED
    order.approved_by_id = user.id
    order.approved_at = utcnow()
    session.flush()
    audit(session, user, "approve", "sales_order", order.id, order.number)
    return order


@dataclass
class BatchChoice:
    stock_level_id: int
    batch_no: str
    expiry_date: object
    free: int          # units this line could take: free stock plus what it holds now
    current: int       # units of this batch reserved for the line now


def batch_choices(session: Session, user: CurrentUser, line_id: int) -> tuple[SalesOrderLine, list[BatchChoice]]:
    """Sellable batches of an approved order line's product in its warehouse, soonest expiry
    first, for choosing batches by hand at picking."""
    require(user, Perm.PICK_DISPATCH)
    line = get_or_404(session, SalesOrderLine, line_id)
    order = get_order(session, user, line.order_id)
    current = {a.stock_level_id: a.quantity for a in line.allocations}
    cutoff = inventory.sellable_cutoff(session)
    levels = session.scalars(
        select(StockLevel).join(StockLevel.batch)
        .where(Batch.product_id == line.product_id, StockLevel.warehouse_id == order.warehouse_id,
               Batch.expiry_date > cutoff)
        .order_by(Batch.expiry_date, Batch.id))
    out = []
    for lvl in levels:
        mine = current.get(lvl.id, 0)
        free = lvl.available + mine
        if free > 0:
            out.append(BatchChoice(lvl.id, lvl.batch.batch_no, lvl.batch.expiry_date, free, mine))
    return line, out


def change_batches(session: Session, user: CurrentUser, line_id: int,
                   picks: dict[int, int]) -> SalesOrder:
    """Replace the batches reserved for one line of an approved order ({stock level id: units}).

    Used when the warehouse picks other batches than the ones reserved automatically (first
    expiry, first out). The units must add up to the line's quantity."""
    require(user, Perm.PICK_DISPATCH)
    line = get_or_404(session, SalesOrderLine, line_id)
    order = get_or_404(session, SalesOrder, line.order_id, lock=True)
    check_visible(user, order)
    if order.status != SOStatus.APPROVED:
        raise ValidationError(f"{order.number} is {order.status.lower()}: batches can only be "
                              "changed on an approved order, before it is marked picked.")
    picks = {k: int(v) for k, v in picks.items() if int(v)}
    if any(v < 0 for v in picks.values()):
        raise ValidationError("Quantities cannot be negative.")
    if sum(picks.values()) != line.quantity:
        raise ValidationError(f"The batches must add up to {line.quantity} (the quantity ordered); "
                              f"they add up to {sum(picks.values())}.")
    before = ", ".join(f"{a.stock_level.batch.batch_no} x{a.quantity}" for a in line.allocations)
    for alloc in list(line.allocations):
        inventory.release(session, get_or_404(session, StockLevel, alloc.stock_level_id, lock=True),
                          alloc.quantity)
    line.allocations.clear()
    session.flush()
    cutoff = inventory.sellable_cutoff(session)
    for level_id, qty in picks.items():
        level = get_or_404(session, StockLevel, level_id, lock=True)
        if level.batch.product_id != line.product_id or level.warehouse_id != order.warehouse_id:
            raise ValidationError("That batch is not this product in this warehouse.")
        if level.batch.expiry_date <= cutoff:
            raise ValidationError(f"Batch {level.batch.batch_no} is expired or too close to expiry to sell.")
        if qty > level.available:
            raise InsufficientStock(f"Batch {level.batch.batch_no} has only {level.available} units free.")
        level.reserved += qty
        line.allocations.append(Allocation(stock_level_id=level.id, quantity=qty))
    session.flush()
    after = ", ".join(f"{session.get(StockLevel, k).batch.batch_no} x{v}" for k, v in picks.items())
    audit(session, user, "change_batches", "sales_order", order.id,
          f"{order.number} {line.product.sku}: {before} -> {after}")
    return order


def mark_picked(session: Session, user: CurrentUser, order_id: int) -> SalesOrder:
    require(user, Perm.PICK_DISPATCH)
    return _pick(session, user, get_or_404(session, SalesOrder, order_id, lock=True))


def _pick(session: Session, user: CurrentUser, order: SalesOrder) -> SalesOrder:
    if order.status != SOStatus.APPROVED:
        raise ValidationError(f"{order.number} must be approved before it can be picked.")
    order.status = SOStatus.PICKED
    order.picked_by_id = user.id
    order.picked_at = utcnow()
    audit(session, user, "pick", "sales_order", order.id, order.number)
    return order


def dispatch(session: Session, user: CurrentUser, order_id: int) -> SalesOrder:
    require(user, Perm.PICK_DISPATCH)
    return _dispatch(session, user, get_or_404(session, SalesOrder, order_id, lock=True))


def _dispatch(session: Session, user: CurrentUser, order: SalesOrder) -> SalesOrder:
    if order.status != SOStatus.PICKED:
        raise ValidationError(f"{order.number} must be picked before it can be dispatched.")
    for line in order.lines:
        for alloc in line.allocations:
            level = get_or_404(session, StockLevel, alloc.stock_level_id, lock=True)
            inventory.consume_reserved(session, user, level, alloc.quantity, order.number)
    order.status = SOStatus.DISPATCHED
    order.dispatched_by_id = user.id
    order.dispatched_at = utcnow()
    session.flush()
    audit(session, user, "dispatch", "sales_order", order.id, order.number)
    return order


def cancel_order(session: Session, user: CurrentUser, order_id: int) -> SalesOrder:
    order = get_or_404(session, SalesOrder, order_id, lock=True)
    if order.status == SOStatus.DRAFT:
        require(user, Perm.CREATE_SALES_ORDERS)
        if order.created_by_id != user.id and not user.can(Perm.APPROVE_SALES_ORDERS):
            raise ValidationError("You can only cancel orders you created.")
    elif order.status in (SOStatus.APPROVED, SOStatus.PICKED):
        require(user, Perm.APPROVE_SALES_ORDERS)
    else:
        raise ValidationError(f"A {order.status.lower()} order cannot be cancelled.")
    for line in order.lines:
        for alloc in list(line.allocations):
            level = get_or_404(session, StockLevel, alloc.stock_level_id, lock=True)
            inventory.release(session, level, alloc.quantity)
        line.allocations.clear()
    order.status = SOStatus.CANCELLED
    session.flush()
    audit(session, user, "cancel", "sales_order", order.id, order.number)
    return order


def get_order(session: Session, user: CurrentUser, order_id: int) -> SalesOrder:
    require(user, Perm.VIEW_SALES_ORDERS)
    order = get_or_404(session, SalesOrder, order_id)
    check_visible(user, order)
    return order


# ---- Attachments (kept in the database so every PC sees them) --------------------------------
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
ATTACHMENT_TYPES = {
    ".pdf": "PDF", ".png": "Image", ".jpg": "Image", ".jpeg": "Image", ".gif": "Image",
    ".bmp": "Image", ".webp": "Image", ".heic": "Image", ".tif": "Image", ".tiff": "Image",
    ".doc": "Word", ".docx": "Word", ".xls": "Excel", ".xlsx": "Excel", ".csv": "Excel",
}


def attachment_filter() -> str:
    """File-dialog filter listing the allowed types."""
    exts = " ".join(f"*{e}" for e in ATTACHMENT_TYPES)
    return f"PDF, pictures, Word and Excel ({exts})"


def add_attachment(session: Session, user: CurrentUser, order_id: int, filename: str,
                   data: bytes) -> OrderAttachment:
    require(user, Perm.CREATE_SALES_ORDERS)
    order = get_order(session, user, order_id)
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    ext = os.path.splitext(name)[1].lower()
    if not name or ext not in ATTACHMENT_TYPES:
        raise ValidationError("Only PDF, picture, Word and Excel files can be attached.")
    if not data:
        raise ValidationError("The file is empty.")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValidationError(f"{name} is {len(data) / 1048576:.1f} MB. Files can be up to 10 MB.")
    att = OrderAttachment(order_id=order.id, filename=name[:200], size=len(data), data=data,
                          uploaded_by_id=user.id, uploaded_at=utcnow())
    session.add(att)
    session.flush()
    audit(session, user, "attach", "sales_order", order.id, f"{order.number}: {name}")
    return att


def get_attachment(session: Session, user: CurrentUser, attachment_id: int) -> tuple[str, bytes]:
    att = get_or_404(session, OrderAttachment, attachment_id)
    get_order(session, user, att.order_id)            # permission + department check
    return att.filename, att.data


def remove_attachment(session: Session, user: CurrentUser, attachment_id: int) -> int:
    """Delete one file from an order. Returns the order id."""
    require(user, Perm.CREATE_SALES_ORDERS)
    att = get_or_404(session, OrderAttachment, attachment_id)
    order = get_order(session, user, att.order_id)
    if att.uploaded_by_id != user.id and not user.can(Perm.APPROVE_SALES_ORDERS):
        raise ValidationError("Only the person who added this file, or a manager, can remove it.")
    audit(session, user, "detach", "sales_order", order.id, f"{order.number}: {att.filename}")
    session.delete(att)
    session.flush()
    return order.id


def payment_label(order: SalesOrder, on) -> str:
    """'Paid', 'Part paid', 'Unpaid', 'Overdue' or '—' (not invoiced) for the orders list."""
    inv = order.invoice
    if inv is None:
        return "—"
    return {"PAID": "Paid", "PARTIALLY PAID": "Part paid", "OVERDUE": "Overdue",
            "UNPAID": "Unpaid", "CANCELLED": "Cancelled"}[inv.status_on(on)]
