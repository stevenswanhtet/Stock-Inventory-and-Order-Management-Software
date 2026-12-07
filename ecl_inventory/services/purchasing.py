"""Purchase orders and goods receiving."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Product, PurchaseOrder, PurchaseOrderLine, Supplier, Warehouse, utcnow
from ..security import CurrentUser, Perm
from . import inventory
from .common import (LIST_LIMIT, ValidationError, audit, get_or_404, next_document_number, require, to_decimal,
                     today)


class POStatus:
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    PARTIAL = "PARTIALLY RECEIVED"
    RECEIVED = "RECEIVED"
    CLOSED = "CLOSED SHORT"          # partly received; the rest will not come
    CANCELLED = "CANCELLED"

    ALL = [DRAFT, APPROVED, PARTIAL, RECEIVED, CLOSED, CANCELLED]
    OPEN = [APPROVED, PARTIAL]


@dataclass
class POLineInput:
    product_id: int
    quantity: int
    unit_cost: Decimal | str | int = 0


@dataclass
class ReceiptInput:
    line_id: int
    quantity: int
    batch_no: str
    expiry_date: dt.date
    manufacture_date: dt.date | None = None
    hold: int = 0           # units damaged / not fit to sell: kept apart on hold


def list_purchase_orders(session: Session, user: CurrentUser, status: str | None = None,
                         search: str = "", limit: int | None = LIST_LIMIT) -> list[PurchaseOrder]:
    require(user, Perm.VIEW_PURCHASE_ORDERS)
    q = (select(PurchaseOrder).options(selectinload(PurchaseOrder.lines),
                                       selectinload(PurchaseOrder.supplier),
                                       selectinload(PurchaseOrder.warehouse))
         .order_by(PurchaseOrder.id.desc()))
    if status:
        q = q.where(PurchaseOrder.status == status)
    if search:
        like = f"%{search.strip().lower()}%"
        q = q.join(PurchaseOrder.supplier).where(
            (PurchaseOrder.number.ilike(like)) | (Supplier.name.ilike(like)))
    if limit:
        q = q.limit(limit)
    return list(session.scalars(q))


def po_total(po: PurchaseOrder) -> Decimal:
    return sum((l.unit_cost * l.quantity for l in po.lines), Decimal(0))


def _validate_lines(session: Session, lines: list[POLineInput]) -> list[POLineInput]:
    if not lines:
        raise ValidationError("Add at least one product line.")
    seen = set()
    out = []
    for ln in lines:
        product = get_or_404(session, Product, ln.product_id)
        if not product.active:
            raise ValidationError(f"{product.name} is inactive.")
        if ln.product_id in seen:
            raise ValidationError(f"{product.name} appears more than once. Combine the lines.")
        seen.add(ln.product_id)
        try:
            qty = int(ln.quantity)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Quantities must be whole numbers.") from exc
        if qty <= 0:
            raise ValidationError(f"Quantity for {product.name} must be greater than zero.")
        cost = to_decimal(ln.unit_cost, "Unit cost")
        if cost < 0:
            raise ValidationError("Unit cost cannot be negative.")
        out.append(POLineInput(product.id, qty, cost))
    return out


def save_purchase_order(session: Session, user: CurrentUser, *, supplier_id: int, warehouse_id: int,
                        lines: list[POLineInput], expected_date: dt.date | None = None,
                        supplier_ref: str = "", notes: str = "",
                        po_id: int | None = None) -> PurchaseOrder:
    require(user, Perm.CREATE_PURCHASE_ORDERS)
    supplier = get_or_404(session, Supplier, supplier_id)
    if not supplier.active:
        raise ValidationError(f"Supplier {supplier.name} is inactive.")
    wh = get_or_404(session, Warehouse, warehouse_id)
    if not wh.active:
        raise ValidationError(f"Warehouse {wh.code} is inactive.")
    clean = _validate_lines(session, lines)
    if po_id:
        po = get_or_404(session, PurchaseOrder, po_id, lock=True)
        if po.status != POStatus.DRAFT:
            raise ValidationError("Only draft purchase orders can be edited.")
        po.lines.clear()
        session.flush()
    else:
        po = PurchaseOrder(number=next_document_number(session, "PO"), order_date=today(),
                           created_by_id=user.id, status=POStatus.DRAFT,
                           supplier_id=supplier.id, warehouse_id=warehouse_id)
        session.add(po)
    po.supplier_id = supplier.id
    po.warehouse_id = warehouse_id
    po.expected_date = expected_date
    po.supplier_ref = supplier_ref.strip()
    po.notes = notes.strip()
    for ln in clean:
        po.lines.append(PurchaseOrderLine(product_id=ln.product_id, quantity=ln.quantity,
                                          unit_cost=ln.unit_cost))
    session.flush()
    audit(session, user, "update" if po_id else "create", "purchase_order", po.id, po.number)
    return po


def approve_purchase_order(session: Session, user: CurrentUser, po_id: int) -> PurchaseOrder:
    require(user, Perm.APPROVE_PURCHASE_ORDERS)
    po = get_or_404(session, PurchaseOrder, po_id, lock=True)
    if po.status != POStatus.DRAFT:
        raise ValidationError(f"{po.number} is {po.status.lower()}, not a draft.")
    po.status = POStatus.APPROVED
    po.approved_by_id = user.id
    po.approved_at = utcnow()
    audit(session, user, "approve", "purchase_order", po.id, po.number)
    return po


def cancel_purchase_order(session: Session, user: CurrentUser, po_id: int) -> PurchaseOrder:
    po = get_or_404(session, PurchaseOrder, po_id, lock=True)
    if po.status == POStatus.DRAFT:
        require(user, Perm.CREATE_PURCHASE_ORDERS)
    else:
        require(user, Perm.APPROVE_PURCHASE_ORDERS)
    if po.status not in (POStatus.DRAFT, POStatus.APPROVED):
        raise ValidationError("Only draft or approved orders with nothing received can be cancelled.")
    po.status = POStatus.CANCELLED
    audit(session, user, "cancel", "purchase_order", po.id, po.number)
    return po


def receive_purchase_order(session: Session, user: CurrentUser, po_id: int,
                           receipts: list[ReceiptInput]) -> PurchaseOrder:
    require(user, Perm.RECEIVE_GOODS)
    po = get_or_404(session, PurchaseOrder, po_id, lock=True)
    if po.status not in POStatus.OPEN:
        raise ValidationError(f"{po.number} is {po.status.lower()}; goods can only be received "
                              "against approved orders.")
    receipts = [r for r in receipts if r.quantity]
    if not receipts:
        raise ValidationError("Enter a quantity for at least one line.")
    lines = {ln.id: ln for ln in po.lines}
    pending: dict[int, int] = {}
    for r in receipts:
        line = lines.get(r.line_id)
        if line is None:
            raise ValidationError("Receipt line does not belong to this order.")
        if r.quantity < 0:
            raise ValidationError("Received quantity cannot be negative.")
        pending[line.id] = pending.get(line.id, 0) + r.quantity
        if pending[line.id] > line.outstanding:
            raise ValidationError(
                f"{line.product.name}: receiving {pending[line.id]} but only "
                f"{line.outstanding} outstanding.")
    for r in receipts:
        line = lines[r.line_id]
        inventory.receive_stock(
            session, user, product_id=line.product_id, warehouse_id=po.warehouse_id,
            batch_no=r.batch_no, expiry_date=r.expiry_date, manufacture_date=r.manufacture_date,
            quantity=r.quantity, unit_cost=line.unit_cost, reference=po.number, hold=r.hold)
        line.quantity_received += r.quantity
        line.product.cost_price = line.unit_cost or line.product.cost_price
    po.status = (POStatus.RECEIVED if all(l.outstanding == 0 for l in po.lines)
                 else POStatus.PARTIAL)
    session.flush()
    audit(session, user, "receive", "purchase_order", po.id,
          f"{po.number}: " + ", ".join(f"{lines[r.line_id].product.sku} x{r.quantity} ({r.batch_no})"
                                       + (f", {r.hold} on hold" if r.hold else "")
                                       for r in receipts))
    return po


def close_short(session: Session, user: CurrentUser, po_id: int, reason: str) -> PurchaseOrder:
    """Close a partly received order when the supplier will not send the rest."""
    require(user, Perm.APPROVE_PURCHASE_ORDERS)
    if not reason.strip():
        raise ValidationError("Give a reason for closing the order (e.g. 'supplier out of stock').")
    po = get_or_404(session, PurchaseOrder, po_id, lock=True)
    if po.status != POStatus.PARTIAL:
        raise ValidationError("Only a partly received order can be closed short. "
                              "Cancel an order that has nothing received.")
    short = ", ".join(f"{l.product.sku} {l.outstanding}" for l in po.lines if l.outstanding)
    po.status = POStatus.CLOSED
    po.close_reason = reason.strip()[:200]
    audit(session, user, "close_short", "purchase_order", po.id,
          f"{po.number}: not delivered {short} ({reason.strip()})")
    return po
