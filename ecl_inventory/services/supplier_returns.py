"""Supplier returns: damaged, wrong or short-dated goods sent back to the supplier.

A return starts from a received purchase order. The goods leave the warehouse at once (they
are recorded in the stock ledger) and the return waits for the supplier to settle it:

    AWAITING  ->  REFUNDED  (money back)
              ->  CREDITED  (credit for a later order; marked used when it is)
              ->  REPLACED  (new goods received against the return)
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import (Batch, PurchaseOrder, StockLevel, StockMovement, Supplier, SupplierReturn,
                      SupplierReturnLine)
from ..security import CurrentUser, Perm
from . import inventory
from .common import (ValidationError, audit, get_or_404, get_settings, next_document_number,
                     require, round_money, to_decimal, today)
from .purchasing import POStatus


class SRStatus:
    AWAITING = "AWAITING"
    REFUNDED = "REFUNDED"
    CREDITED = "CREDITED"
    REPLACED = "REPLACED"

    ALL = [AWAITING, REFUNDED, CREDITED, REPLACED]
    LABEL = {AWAITING: "Awaiting refund", REFUNDED: "Refunded", CREDITED: "Credit from supplier",
             REPLACED: "Replaced"}


RETURN_REASONS = ["Damaged on arrival", "Wrong item / strength", "Short-dated on arrival",
                  "Expired on arrival", "Quality complaint / recall", "Over-delivered", "Other"]
REFUND_METHODS = ["Bank transfer", "Cash", "Cheque", "Mobile payment", "Other"]


@dataclass
class Returnable:
    """Stock from a purchase order that can be sent back."""
    stock_level_id: int
    product: str
    batch_no: str
    expiry_date: dt.date
    held: int          # on hold (e.g. damaged on arrival)
    free: int          # in stock, not reserved for a customer order
    unit_cost: Decimal

    @property
    def returnable(self) -> int:
        return self.held + self.free


@dataclass
class ReturnLineInput:
    stock_level_id: int
    quantity: int


def returnable_stock(session: Session, user: CurrentUser, po_id: int) -> list[Returnable]:
    """The batches received on ``po_id`` that are still in its warehouse."""
    require(user, Perm.CREATE_PURCHASE_ORDERS)
    po = get_or_404(session, PurchaseOrder, po_id)
    cost = {l.product_id: l.unit_cost for l in po.lines}
    batch_ids = set(session.scalars(
        select(StockMovement.batch_id).where(StockMovement.reference == po.number,
                                             StockMovement.warehouse_id == po.warehouse_id,
                                             StockMovement.quantity > 0)))
    out = []
    if not batch_ids:
        return out
    for lvl in session.scalars(
            select(StockLevel).join(StockLevel.batch)
            .where(StockLevel.batch_id.in_(batch_ids), StockLevel.warehouse_id == po.warehouse_id)
            .order_by(Batch.expiry_date)):
        held = lvl.held or 0
        free = max(lvl.quantity - lvl.reserved - held, 0)
        if held + free <= 0:
            continue
        b = lvl.batch
        out.append(Returnable(lvl.id, b.product.display_name, b.batch_no, b.expiry_date, held, free,
                              cost.get(b.product_id, b.unit_cost)))
    return out


def create_return(session: Session, user: CurrentUser, po_id: int, lines: list[ReturnLineInput],
                  reason: str, notes: str = "") -> SupplierReturn:
    """Send goods from a received purchase order back to the supplier.

    Units on hold are returned first, then free stock. The stock leaves the warehouse now."""
    require(user, Perm.CREATE_PURCHASE_ORDERS)
    po = get_or_404(session, PurchaseOrder, po_id, lock=True)
    if po.status not in (POStatus.PARTIAL, POStatus.RECEIVED, POStatus.CLOSED):
        raise ValidationError("Goods can only be returned from an order that has been received.")
    if not reason.strip():
        raise ValidationError("Choose the reason for the return.")
    lines = [l for l in lines if l.quantity]
    if not lines:
        raise ValidationError("Enter a quantity to return on at least one line.")
    allowed = {r.stock_level_id: r for r in returnable_stock(session, user, po_id)}
    decimals = get_settings(session).currency_decimals
    sr = SupplierReturn(number=next_document_number(session, "SR"), supplier_id=po.supplier_id,
                        purchase_order_id=po.id, warehouse_id=po.warehouse_id,
                        status=SRStatus.AWAITING, return_date=today(), reason=reason.strip()[:60],
                        notes=notes.strip(), created_by_id=user.id, total=Decimal(0))
    session.add(sr)
    session.flush()
    total = Decimal(0)
    for ln in lines:
        info = allowed.get(ln.stock_level_id)
        if info is None:
            raise ValidationError("That stock was not received on this purchase order.")
        if ln.quantity < 0 or ln.quantity > info.returnable:
            raise ValidationError(f"{info.product} batch {info.batch_no}: you can return at most "
                                  f"{info.returnable}.")
        level = get_or_404(session, StockLevel, ln.stock_level_id, lock=True)
        from_hold = min(level.held or 0, ln.quantity)
        level.held = (level.held or 0) - from_hold
        inventory._move(session, user, level, -ln.quantity, inventory.MovementType.SUPPLIER_RETURN,
                        sr.number, f"{reason.strip()} ({po.number})")
        sr.lines.append(SupplierReturnLine(batch_id=level.batch_id, quantity=ln.quantity,
                                           unit_cost=info.unit_cost, from_hold=from_hold > 0))
        total += info.unit_cost * ln.quantity
    sr.total = round_money(total, decimals)
    session.flush()
    audit(session, user, "create", "supplier_return", sr.id,
          f"{sr.number} for {po.number}: " + ", ".join(
              f"{l.batch.product.sku} x{l.quantity} ({l.batch.batch_no})" for l in sr.lines)
          + f" - {reason.strip()}")
    return sr


def list_returns(session: Session, user: CurrentUser, status: str | None = None,
                 search: str = "", supplier_id: int | None = None) -> list[SupplierReturn]:
    require(user, Perm.VIEW_PURCHASE_ORDERS)
    q = (select(SupplierReturn)
         .options(selectinload(SupplierReturn.supplier), selectinload(SupplierReturn.purchase_order),
                  selectinload(SupplierReturn.lines).selectinload(SupplierReturnLine.batch)
                  .selectinload(Batch.product), selectinload(SupplierReturn.warehouse))
         .order_by(SupplierReturn.id.desc()))
    if status:
        q = q.where(SupplierReturn.status == status)
    if supplier_id:
        q = q.where(SupplierReturn.supplier_id == supplier_id)
    if search:
        like = f"%{search.strip().lower()}%"
        q = q.join(SupplierReturn.supplier).where(
            SupplierReturn.number.ilike(like) | Supplier.name.ilike(like))
    return list(session.scalars(q))


def _awaiting(session: Session, return_id: int) -> SupplierReturn:
    sr = get_or_404(session, SupplierReturn, return_id, lock=True)
    if sr.status != SRStatus.AWAITING:
        raise ValidationError(f"{sr.number} has already been settled "
                              f"({SRStatus.LABEL[sr.status].lower()}).")
    return sr


def settle(session: Session, user: CurrentUser, return_id: int, kind: str, amount,
           settled_date: dt.date | None = None, method: str = "", reference: str = "") -> SupplierReturn:
    """Record the supplier's refund (``kind`` = REFUNDED) or credit note (CREDITED)."""
    require(user, Perm.APPROVE_PURCHASE_ORDERS)
    if kind not in (SRStatus.REFUNDED, SRStatus.CREDITED):
        raise ValidationError("Choose refund or credit.")
    sr = _awaiting(session, return_id)
    amount = round_money(to_decimal(amount, "Amount"), get_settings(session).currency_decimals)
    if amount <= 0:
        raise ValidationError("The amount must be greater than zero.")
    settled_date = settled_date or today()
    if settled_date > today():
        raise ValidationError("The date cannot be in the future.")
    if settled_date < sr.return_date:
        raise ValidationError("The date cannot be before the goods were returned.")
    sr.status = kind
    sr.settled_amount = amount
    sr.settled_date = settled_date
    sr.settle_method = (method or "").strip()[:40] if kind == SRStatus.REFUNDED else "Credit note"
    sr.settle_reference = (reference or "").strip()[:80]
    sr.settled_by_id = user.id
    session.flush()
    short = sr.total - amount
    audit(session, user, kind.lower(), "supplier_return", sr.id,
          f"{sr.number}: {amount:,} {'refunded' if kind == SRStatus.REFUNDED else 'credit'}"
          + (f" ({short:,} less than the goods' cost)" if short > 0 else ""))
    return sr


def receive_replacement(session: Session, user: CurrentUser, return_id: int,
                        receipts: list[tuple[int, str, dt.date, int]]) -> SupplierReturn:
    """The supplier replaced the goods: receive (product_id, batch no., expiry, quantity)."""
    require(user, Perm.RECEIVE_GOODS)
    sr = _awaiting(session, return_id)
    receipts = [r for r in receipts if r[3]]
    if not receipts:
        raise ValidationError("Enter the replacement goods received.")
    sent = defaultdict(int)
    for l in sr.lines:
        sent[l.batch.product_id] += l.quantity
    got = defaultdict(int)
    for product_id, batch_no, expiry, qty in receipts:
        if product_id not in sent:
            raise ValidationError("A replacement must be for a product that was returned.")
        got[product_id] += qty
        if got[product_id] > sent[product_id]:
            raise ValidationError("You cannot receive more than was returned.")
        unit_cost = next(l.unit_cost for l in sr.lines if l.batch.product_id == product_id)
        inventory.receive_stock(session, user, product_id=product_id, warehouse_id=sr.warehouse_id,
                                batch_no=batch_no, expiry_date=expiry, quantity=qty,
                                unit_cost=unit_cost, reference=sr.number, note="Replacement")
    sr.status = SRStatus.REPLACED
    sr.settled_date = today()
    sr.settled_by_id = user.id
    sr.settled_amount = round_money(sum((
        next(l.unit_cost for l in sr.lines if l.batch.product_id == pid) * q
        for pid, q in got.items()), Decimal(0)), get_settings(session).currency_decimals)
    session.flush()
    audit(session, user, "replaced", "supplier_return", sr.id,
          f"{sr.number}: replacement received ({sum(got.values())} units)")
    return sr


def use_credit(session: Session, user: CurrentUser, return_id: int, po_number: str) -> SupplierReturn:
    """Mark a supplier credit as used on a later purchase order."""
    require(user, Perm.APPROVE_PURCHASE_ORDERS)
    sr = get_or_404(session, SupplierReturn, return_id, lock=True)
    if sr.status != SRStatus.CREDITED:
        raise ValidationError("Only a credit from the supplier can be marked as used.")
    if sr.credit_used_on:
        raise ValidationError(f"This credit was already used on {sr.credit_used_on}.")
    po = session.scalars(select(PurchaseOrder).where(
        PurchaseOrder.number == po_number.strip().upper())).first()
    if po is None:
        raise ValidationError(f"Purchase order {po_number.strip()} was not found.")
    if po.supplier_id != sr.supplier_id:
        raise ValidationError(f"{po.number} is for a different supplier.")
    sr.credit_used_on = po.number
    audit(session, user, "credit_used", "supplier_return", sr.id, f"{sr.number}: used on {po.number}")
    return sr


def open_credit(session: Session, supplier_id: int) -> Decimal:
    """Credit the supplier owes us that has not been used on an order yet."""
    return sum((sr.settled_amount for sr in session.scalars(
        select(SupplierReturn).where(SupplierReturn.supplier_id == supplier_id,
                                     SupplierReturn.status == SRStatus.CREDITED,
                                     SupplierReturn.credit_used_on == ""))), Decimal(0))


@dataclass
class SupplierReturnSummary:
    supplier: str
    returns: int = 0
    value: Decimal = Decimal(0)          # cost of goods sent back
    awaiting: Decimal = Decimal(0)       # still to be settled
    refunded: Decimal = Decimal(0)
    credit_unused: Decimal = Decimal(0)
    replaced: Decimal = Decimal(0)


def summary(session: Session, user: CurrentUser, start: dt.date | None = None,
            end: dt.date | None = None) -> list[SupplierReturnSummary]:
    """Returns per supplier: what was sent back and how much is still owed to us."""
    require(user, Perm.VIEW_COSTS)
    q = select(SupplierReturn).options(selectinload(SupplierReturn.supplier))
    if start:
        q = q.where(SupplierReturn.return_date >= start)
    if end:
        q = q.where(SupplierReturn.return_date <= end)
    rows: dict[int, SupplierReturnSummary] = {}
    for sr in session.scalars(q):
        r = rows.setdefault(sr.supplier_id, SupplierReturnSummary(sr.supplier.name))
        r.returns += 1
        r.value += sr.total
        if sr.status == SRStatus.AWAITING:
            r.awaiting += sr.total
        elif sr.status == SRStatus.REFUNDED:
            r.refunded += sr.settled_amount
        elif sr.status == SRStatus.CREDITED and not sr.credit_used_on:
            r.credit_unused += sr.settled_amount
        elif sr.status == SRStatus.REPLACED:
            r.replaced += sr.settled_amount
    return sorted(rows.values(), key=lambda r: (r.awaiting, r.value), reverse=True)


__all__ = ["SRStatus", "RETURN_REASONS", "REFUND_METHODS", "Returnable", "ReturnLineInput",
           "returnable_stock", "create_return", "list_returns", "settle", "receive_replacement",
           "use_credit", "open_credit", "summary"]
