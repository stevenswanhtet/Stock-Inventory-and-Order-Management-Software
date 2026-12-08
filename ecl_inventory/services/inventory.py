"""Stock: batches, receipts, adjustments, transfers and FEFO allocation."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from ..models import Batch, Product, StockLevel, StockMovement, Warehouse
from ..security import CurrentUser, Perm
from .common import (InsufficientStock, ValidationError, audit, get_or_404, get_settings, require,
                     today)


class MovementType:
    RECEIPT = "RECEIPT"
    ADJUSTMENT = "ADJUSTMENT"
    TRANSFER_OUT = "TRANSFER_OUT"
    TRANSFER_IN = "TRANSFER_IN"
    DISPATCH = "DISPATCH"
    OPENING = "OPENING"
    SUPPLIER_RETURN = "SUPPLIER_RETURN"
    INVOICE_CANCELLED = "INVOICE_CANCEL"     # goods of a cancelled invoice back on the shelf


ADJUSTMENT_REASONS = [
    "Stock count correction",
    "Damaged",
    "Expired - written off",
    "Recalled",
    "Sample / promotional",
    "Returned by customer",
    "Other",
]


def _lock_level(session: Session, batch_id: int, warehouse_id: int, create: bool) -> StockLevel | None:
    level = session.scalars(
        select(StockLevel)
        .where(StockLevel.batch_id == batch_id, StockLevel.warehouse_id == warehouse_id)
        .with_for_update()
    ).first()
    if level is None and create:
        level = StockLevel(batch_id=batch_id, warehouse_id=warehouse_id, quantity=0, reserved=0)
        session.add(level)
        session.flush()
    return level


def _move(session: Session, user: CurrentUser | None, level: StockLevel, qty: int, mtype: str,
          reference: str = "", note: str = "") -> None:
    if level.quantity + qty < level.reserved + (level.held or 0):
        raise InsufficientStock(
            f"Cannot remove {abs(qty)}: only {level.quantity - level.reserved - (level.held or 0)} "
            f"free (not reserved or on hold) in batch {level.batch.batch_no} at {level.warehouse.code}.")
    level.quantity += qty
    session.add(StockMovement(
        user_id=user.id if user else None, batch_id=level.batch_id, warehouse_id=level.warehouse_id,
        quantity=qty, movement_type=mtype, reference=reference, note=note,
    ))
    session.flush()


def get_or_create_batch(session: Session, product_id: int, batch_no: str, expiry_date: dt.date,
                        manufacture_date: dt.date | None = None,
                        unit_cost: Decimal | None = None) -> Batch:
    batch_no = batch_no.strip().upper()
    if not batch_no:
        raise ValidationError("Batch number is required.")
    if not isinstance(expiry_date, dt.date):
        raise ValidationError("Expiry date is required.")
    if manufacture_date and manufacture_date >= expiry_date:
        raise ValidationError("Manufacture date must be before the expiry date.")
    batch = session.scalars(
        select(Batch).where(Batch.product_id == product_id, Batch.batch_no == batch_no)
    ).first()
    if batch is None:
        batch = Batch(product_id=product_id, batch_no=batch_no, expiry_date=expiry_date,
                      manufacture_date=manufacture_date, unit_cost=unit_cost or Decimal(0))
        session.add(batch)
        session.flush()
    elif batch.expiry_date != expiry_date:
        raise ValidationError(
            f"Batch {batch_no} already exists with expiry {batch.expiry_date:%d %b %Y}. "
            "Check the expiry date on the packaging.")
    return batch


def receive_stock(session: Session, user: CurrentUser | None, *, product_id: int, warehouse_id: int,
                  batch_no: str, expiry_date: dt.date, quantity: int,
                  manufacture_date: dt.date | None = None, unit_cost: Decimal | None = None,
                  reference: str = "", note: str = "",
                  movement_type: str = MovementType.RECEIPT, hold: int = 0) -> StockLevel:
    """Add stock for a batch. Used by PO receiving and opening balances.

    ``hold``: how many of the received units to keep apart (e.g. damaged on arrival)."""
    if user is not None:
        require(user, Perm.RECEIVE_GOODS)
    if quantity <= 0:
        raise ValidationError("Quantity received must be greater than zero.")
    product = get_or_404(session, Product, product_id)
    wh = get_or_404(session, Warehouse, warehouse_id)
    if not wh.active:
        raise ValidationError(f"Warehouse {wh.code} is inactive.")
    if expiry_date <= today():
        raise ValidationError(f"Cannot receive {product.name} batch {batch_no}: it has already expired.")
    batch = get_or_create_batch(session, product.id, batch_no, expiry_date, manufacture_date, unit_cost)
    level = _lock_level(session, batch.id, wh.id, create=True)
    assert level is not None
    if not 0 <= hold <= quantity:
        raise ValidationError("The quantity put on hold must be between 0 and the quantity received.")
    _move(session, user, level, quantity, movement_type, reference, note)
    if hold:
        level.held = (level.held or 0) + hold
        session.flush()
    return level


def set_hold(session: Session, user: CurrentUser, stock_level_id: int, delta: int,
             reason: str = "") -> StockLevel:
    """Put stock on hold (``delta`` > 0) or release it back to sellable stock (``delta`` < 0)."""
    require(user, Perm.ADJUST_STOCK)
    if delta == 0:
        raise ValidationError("Enter a quantity.")
    level = get_or_404(session, StockLevel, stock_level_id, lock=True)
    held = level.held or 0
    if delta > 0 and delta > level.quantity - level.reserved - held:
        raise InsufficientStock(f"Only {level.quantity - level.reserved - held} free units can be put on hold.")
    if delta < 0 and -delta > held:
        raise ValidationError(f"Only {held} units are on hold.")
    level.held = held + delta
    session.flush()
    audit(session, user, "hold" if delta > 0 else "release_hold", "stock", level.id,
          f"{level.batch.product.sku} batch {level.batch.batch_no} @ {level.warehouse.code}: "
          f"{'held' if delta > 0 else 'released'} {abs(delta)}" + (f" ({reason.strip()})" if reason.strip() else ""))
    return level


def add_opening_stock(session: Session, user: CurrentUser, *, product_id: int, warehouse_id: int,
                      batch_no: str, expiry_date: dt.date | None, quantity: int,
                      unit_cost: Decimal | None = None, note: str = "") -> StockLevel:
    """Stock already on the shelves when the company starts using the system."""
    require(user, Perm.RECEIVE_GOODS, Perm.ADJUST_STOCK)
    if not batch_no.strip():
        raise ValidationError("Enter the batch / lot number printed on the packaging.")
    if expiry_date is None:
        raise ValidationError("Enter the expiry date printed on the packaging.")
    product = get_or_404(session, Product, product_id)
    if unit_cost is None or unit_cost <= 0:
        unit_cost = product.cost_price
    level = receive_stock(session, user, product_id=product_id, warehouse_id=warehouse_id,
                          batch_no=batch_no.strip(), expiry_date=expiry_date, quantity=quantity,
                          unit_cost=unit_cost, reference="Opening stock", note=note.strip(),
                          movement_type=MovementType.OPENING)
    audit(session, user, "opening_stock", "stock", level.id,
          f"{product.sku} batch {batch_no.strip()} @ {level.warehouse.code}: +{quantity}")
    return level


def adjust_stock(session: Session, user: CurrentUser, stock_level_id: int, delta: int, reason: str,
                 note: str = "") -> StockLevel:
    require(user, Perm.ADJUST_STOCK)
    if delta == 0:
        raise ValidationError("Adjustment quantity cannot be zero.")
    if not reason.strip():
        raise ValidationError("A reason is required for every stock adjustment.")
    level = get_or_404(session, StockLevel, stock_level_id, lock=True)
    _move(session, user, level, delta, MovementType.ADJUSTMENT, reason.strip(), note.strip())
    audit(session, user, "adjust", "stock", level.id,
          f"{level.batch.product.sku} batch {level.batch.batch_no} @ {level.warehouse.code}: "
          f"{delta:+d} ({reason})")
    return level


def transfer_stock(session: Session, user: CurrentUser, stock_level_id: int, to_warehouse_id: int,
                   quantity: int, note: str = "") -> StockLevel:
    require(user, Perm.TRANSFER_STOCK)
    if quantity <= 0:
        raise ValidationError("Transfer quantity must be greater than zero.")
    source = get_or_404(session, StockLevel, stock_level_id, lock=True)
    if source.warehouse_id == to_warehouse_id:
        raise ValidationError("Choose a different destination warehouse.")
    dest_wh = get_or_404(session, Warehouse, to_warehouse_id)
    if not dest_wh.active:
        raise ValidationError(f"Warehouse {dest_wh.code} is inactive.")
    ref = f"{source.warehouse.code}->{dest_wh.code}"
    _move(session, user, source, -quantity, MovementType.TRANSFER_OUT, ref, note)
    dest = _lock_level(session, source.batch_id, dest_wh.id, create=True)
    assert dest is not None
    _move(session, user, dest, quantity, MovementType.TRANSFER_IN, ref, note)
    audit(session, user, "transfer", "stock", source.id,
          f"{source.batch.product.sku} batch {source.batch.batch_no}: {quantity} {ref}")
    return dest


# --- Queries ----------------------------------------------------------------

@dataclass
class StockRow:
    stock_level_id: int
    product_id: int
    sku: str
    product: str
    unit: str
    batch_no: str
    expiry_date: dt.date
    warehouse_id: int
    warehouse: str
    quantity: int
    reserved: int
    unit_cost: Decimal
    held: int = 0

    @property
    def available(self) -> int:
        return self.quantity - self.reserved - self.held

    def days_to_expiry(self, on: dt.date | None = None) -> int:
        return (self.expiry_date - (on or today())).days


def list_stock(session: Session, user: CurrentUser, *, search: str = "",
               warehouse_id: int | None = None, product_id: int | None = None,
               include_zero: bool = False, expiring_within_days: int | None = None) -> list[StockRow]:
    require(user, Perm.VIEW_STOCK)
    q = (select(StockLevel).join(StockLevel.batch).join(Batch.product).join(StockLevel.warehouse)
         .options(joinedload(StockLevel.batch).joinedload(Batch.product),
                  joinedload(StockLevel.warehouse))
         .order_by(Product.name, Batch.expiry_date, Warehouse.code))
    if not include_zero:
        q = q.where(StockLevel.quantity > 0)
    if warehouse_id:
        q = q.where(StockLevel.warehouse_id == warehouse_id)
    if product_id:
        q = q.where(Batch.product_id == product_id)
    if expiring_within_days is not None:
        q = q.where(Batch.expiry_date <= today() + dt.timedelta(days=expiring_within_days))
    if search:
        like = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(Product.name).like(like), func.lower(Product.sku).like(like),
                        func.lower(Product.generic_name).like(like),
                        func.lower(Batch.batch_no).like(like)))
    rows = []
    for lvl in session.scalars(q).unique():
        b, p = lvl.batch, lvl.batch.product
        rows.append(StockRow(lvl.id, p.id, p.sku, p.display_name, p.unit, b.batch_no, b.expiry_date,
                             lvl.warehouse_id, lvl.warehouse.code, lvl.quantity, lvl.reserved,
                             b.unit_cost, lvl.held or 0))
    return rows


def sellable_cutoff(session: Session) -> dt.date:
    """Batches expiring on or before this date cannot be sold."""
    return today() + dt.timedelta(days=get_settings(session).min_shelf_life_days)


def available_to_sell(session: Session, product_id: int, warehouse_id: int) -> int:
    cutoff = sellable_cutoff(session)
    q = (select(func.coalesce(func.sum(StockLevel.quantity - StockLevel.reserved - StockLevel.held), 0))
         .join(StockLevel.batch)
         .where(Batch.product_id == product_id, StockLevel.warehouse_id == warehouse_id,
                Batch.expiry_date > cutoff))
    return int(session.scalar(q) or 0)


def allocate_fefo(session: Session, product_id: int, warehouse_id: int,
                  quantity: int) -> list[tuple[StockLevel, int]]:
    """Reserve ``quantity`` from the batches that expire first (FEFO).

    Rows are locked while reserving so concurrent approvals cannot over-commit
    the same stock. Expired batches, and batches inside the minimum shelf-life
    window, are never allocated.
    """
    cutoff = sellable_cutoff(session)
    levels = list(session.scalars(
        select(StockLevel).join(StockLevel.batch)
        .where(Batch.product_id == product_id, StockLevel.warehouse_id == warehouse_id,
               Batch.expiry_date > cutoff,
               StockLevel.quantity > StockLevel.reserved + StockLevel.held)
        .order_by(Batch.expiry_date, Batch.id)
        .with_for_update(of=StockLevel)
    ))
    remaining = quantity
    picks: list[tuple[StockLevel, int]] = []
    for lvl in levels:
        if remaining <= 0:
            break
        take = min(lvl.quantity - lvl.reserved - (lvl.held or 0), remaining)
        if take > 0:
            picks.append((lvl, take))
            remaining -= take
    if remaining > 0:
        product = session.get(Product, product_id)
        wh = session.get(Warehouse, warehouse_id)
        raise InsufficientStock(
            f"Not enough sellable stock of {product.display_name if product else product_id} "
            f"at {wh.code if wh else warehouse_id}: need {quantity}, "
            f"available {quantity - remaining}.")
    for lvl, take in picks:
        lvl.reserved += take
    session.flush()
    return picks


def release(session: Session, level: StockLevel, quantity: int) -> None:
    level.reserved = max(level.reserved - quantity, 0)
    session.flush()


def put_back(session: Session, user: CurrentUser, stock_level_id: int, quantity: int,
             reference: str, note: str = "") -> None:
    """Return dispatched units to the batch and warehouse they came from."""
    level = get_or_404(session, StockLevel, stock_level_id, lock=True)
    _move(session, user, level, quantity, MovementType.INVOICE_CANCELLED, reference, note)


def consume_reserved(session: Session, user: CurrentUser, level: StockLevel, quantity: int,
                     reference: str) -> None:
    """Dispatch reserved stock: reduces both reserved and on-hand quantities."""
    if level.reserved < quantity:
        raise InsufficientStock(f"Reservation mismatch on batch {level.batch.batch_no}.")
    level.reserved -= quantity
    _move(session, user, level, -quantity, MovementType.DISPATCH, reference)


def movement_history(session: Session, user: CurrentUser, stock_level_id: int | None = None,
                     limit: int = 500) -> list[StockMovement]:
    require(user, Perm.VIEW_STOCK)
    q = (select(StockMovement)
         .options(joinedload(StockMovement.batch).joinedload(Batch.product),
                  joinedload(StockMovement.warehouse), joinedload(StockMovement.user))
         .order_by(StockMovement.timestamp.desc(), StockMovement.id.desc()).limit(limit))
    if stock_level_id:
        lvl = get_or_404(session, StockLevel, stock_level_id)
        q = q.where(StockMovement.batch_id == lvl.batch_id,
                    StockMovement.warehouse_id == lvl.warehouse_id)
    return list(session.scalars(q))
