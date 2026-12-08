"""Invoices and customer payments."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from ..models import Customer, Invoice, InvoiceLine, Payment, SalesOrder, open_invoice, utcnow
from ..security import CurrentUser, Perm
from .common import (LIST_LIMIT, ValidationError, audit, get_or_404, get_settings, next_document_number,
                     require, round_money, to_decimal, today)
from . import inventory
from . import sales as sales_service
from .sales import SOLineInput, SOStatus, price_lines

PAYMENT_METHODS = ["Bank transfer", "Cash", "Cheque", "Mobile payment", "Other"]
INVOICE_STATUSES = ["UNPAID", "PARTIALLY PAID", "OVERDUE", "PAID", "CANCELLED"]


def _status_condition(status: str, on: dt.date):
    """SQL condition matching ``Invoice.status_on(on) == status``."""
    live = Invoice.cancelled_at.is_(None)
    owed = open_invoice()
    return {
        "CANCELLED": Invoice.cancelled_at.is_not(None),
        "PAID": and_(live, Invoice.total <= Invoice.amount_paid),
        "OVERDUE": and_(owed, Invoice.due_date < on),
        "PARTIALLY PAID": and_(owed, Invoice.due_date >= on, Invoice.amount_paid > 0),
        "UNPAID": and_(owed, Invoice.due_date >= on, Invoice.amount_paid <= 0),
    }[status]


def create_invoice(session: Session, user: CurrentUser, order_id: int,
                   issue_date: dt.date | None = None, notes: str = "",
                   bill_to_name: str | None = None, bill_to_address: str | None = None,
                   extra_discount_type: str | None = None, extra_discount_value=None,
                   discount_reason: str | None = None) -> Invoice:
    """Invoice a dispatched order. One invoice line per product batch shipped.

    The order's whole-order discount is used unless a new one is given here (the person
    invoicing can still agree a discount, e.g. for prompt payment)."""
    require(user, Perm.CREATE_INVOICES)
    order = get_or_404(session, SalesOrder, order_id, lock=True)
    sales_service.check_visible(user, order)
    if issue_date and issue_date > today():
        raise ValidationError("Invoice date cannot be in the future.")
    if order.status != SOStatus.DISPATCHED:
        raise ValidationError(f"{order.number} must be dispatched before it can be invoiced "
                              f"(currently {order.status.lower()}).")
    if order.invoice is not None:
        raise ValidationError(f"{order.number} has already been invoiced ({order.invoice.number}).")
    if extra_discount_type is not None and (
            (extra_discount_type or "", to_decimal(extra_discount_value or 0, "Extra discount"))
            != (order.extra_discount_type or "", order.extra_discount_value or Decimal(0))
            or (discount_reason is not None and discount_reason.strip() != order.discount_reason)):
        sales_service.set_extra_discount(
            session, user, order, extra_discount_type, extra_discount_value,
            order.discount_reason if discount_reason is None else discount_reason)
    settings = get_settings(session)
    decimals = settings.currency_decimals
    issue_date = issue_date or today()
    customer = order.customer
    terms = customer.payment_terms_days if customer.payment_terms_days is not None \
        else settings.payment_terms_days

    inv = Invoice(
        number=next_document_number(session, "INV", issue_date), order_id=order.id,
        customer_id=customer.id, issue_date=issue_date,
        department_id=order.department_id, salesperson_id=order.salesperson_id,
        due_date=issue_date + dt.timedelta(days=terms),
        bill_to_name=(bill_to_name or "").strip() or customer.name,
        bill_to_address=customer.billing_address if bill_to_address is None else bill_to_address.strip(),
        bill_to_tax_id=customer.tax_id, ship_to_address=order.delivery_address,
        customer_ref=order.customer_ref, notes=notes.strip(), created_by_id=user.id,
        subtotal=Decimal(0), discount_total=Decimal(0), tax_total=Decimal(0), total=Decimal(0),
    )
    parts = []
    for line in order.lines:
        for batch, qty in ([(a.stock_level.batch, a.quantity) for a in line.allocations]
                           or [(None, line.quantity)]):
            parts.append((line, batch, qty))
    amounts = price_lines([(qty, line.unit_price, line.discount_pct, line.tax_rate)
                           for line, _b, qty in parts],
                          order.extra_discount_type, order.extra_discount_value, decimals)
    gross_total = disc_total = net_total = tax_total = extra_total = Decimal(0)
    for pos, ((line, batch, qty), amt) in enumerate(zip(parts, amounts), start=1):
        product = line.product
        inv.lines.append(InvoiceLine(
            position=pos, product_id=product.id, sku=product.sku,
            description=product.display_name + (f" ({product.pack_size})" if product.pack_size else ""),
            batch_no=batch.batch_no if batch else "",
            expiry_date=batch.expiry_date if batch else None, unit=product.unit,
            quantity=qty, unit_price=line.unit_price, discount_pct=line.discount_pct,
            tax_rate=line.tax_rate, net_amount=amt.net, tax_amount=amt.tax, line_total=amt.total,
            extra_discount=amt.extra,
            unit_cost=(batch.unit_cost if batch else None) or product.cost_price or Decimal(0),
        ))
        gross_total += amt.gross
        disc_total += amt.discount + amt.extra
        extra_total += amt.extra
        net_total += amt.net
        tax_total += amt.tax
    inv.extra_discount = extra_total
    inv.discount_reason = order.discount_reason if disc_total else ""
    inv.subtotal = gross_total
    inv.discount_total = disc_total
    inv.tax_total = tax_total
    inv.total = net_total + tax_total
    session.add(inv)
    order.status = SOStatus.INVOICED
    session.flush()
    audit(session, user, "create", "invoice", inv.id, f"{inv.number} for {order.number}")
    return inv


def quick_invoice(session: Session, user: CurrentUser, *, department_id: int, customer_id: int,
                  warehouse_id: int, lines: list[SOLineInput], salesperson_id: int | None = None,
                  issue_date: dt.date | None = None, customer_ref: str = "",
                  delivery_address: str = "", notes: str = "", bill_to_name: str | None = None,
                  bill_to_address: str | None = None, extra_discount_type: str = "",
                  extra_discount_value=0, discount_reason: str = "") -> Invoice:
    """Create an invoice directly from a filled-in form.

    In one transaction this records an order, reserves stock first-expiry-first-out,
    deducts it from the warehouse and issues the invoice. If anything fails (e.g. not
    enough stock) nothing is saved.
    """
    require(user, Perm.QUICK_INVOICE, Perm.CREATE_SALES_ORDERS, Perm.CREATE_INVOICES)
    order = sales_service.save_order(
        session, user, customer_id=customer_id, warehouse_id=warehouse_id, lines=lines,
        customer_ref=customer_ref, delivery_address=delivery_address,
        notes=("Quick invoice. " + notes).strip(), department_id=department_id,
        salesperson_id=salesperson_id, extra_discount_type=extra_discount_type,
        extra_discount_value=extra_discount_value, discount_reason=discount_reason)
    sales_service._approve(session, user, order)
    sales_service._pick(session, user, order)
    sales_service._dispatch(session, user, order)
    inv = create_invoice(session, user, order.id, issue_date=issue_date, notes=notes,
                         bill_to_name=bill_to_name, bill_to_address=bill_to_address)
    audit(session, user, "quick_invoice", "invoice", inv.id, f"{inv.number} ({order.number})")
    return inv


def list_invoices(session: Session, user: CurrentUser, status: str | None = None,
                  search: str = "", customer_id: int | None = None,
                  department_id: int | None = None, salesperson_id: int | None = None,
                  limit: int | None = LIST_LIMIT) -> list[Invoice]:
    require(user, Perm.VIEW_INVOICES)
    q = (select(Invoice).options(selectinload(Invoice.customer), selectinload(Invoice.order),
                                 selectinload(Invoice.salesperson), selectinload(Invoice.department))
         .where(sales_service.visible_to(user, Invoice))
         .order_by(Invoice.id.desc()))
    if department_id:
        q = q.where(Invoice.department_id == department_id)
    if salesperson_id:
        q = q.where(Invoice.salesperson_id == salesperson_id)
    if customer_id:
        q = q.where(Invoice.customer_id == customer_id)
    if search:
        like = f"%{search.strip().lower()}%"
        q = q.join(Invoice.customer).where(
            (Invoice.number.ilike(like)) | (Customer.name.ilike(like)) | (Invoice.customer_ref.ilike(like)))
    if status:
        q = q.where(_status_condition(status, today()))
    if limit:
        q = q.limit(limit)
    return list(session.scalars(q))


def get_invoice(session: Session, user: CurrentUser, invoice_id: int) -> Invoice:
    require(user, Perm.VIEW_INVOICES)
    inv = get_or_404(session, Invoice, invoice_id)
    sales_service.check_visible(user, inv)
    return inv


def record_payment(session: Session, user: CurrentUser, invoice_id: int, *, amount,
                   payment_date: dt.date | None = None, method: str = "Bank transfer",
                   reference: str = "", note: str = "") -> Payment:
    require(user, Perm.RECORD_PAYMENTS)
    inv = get_or_404(session, Invoice, invoice_id, lock=True)
    sales_service.check_visible(user, inv)
    if inv.cancelled_at:
        raise ValidationError(f"{inv.number} has been cancelled.")
    decimals = get_settings(session).currency_decimals
    amount = round_money(to_decimal(amount, "Amount"), decimals)
    if amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")
    if amount > inv.balance:
        raise ValidationError(f"Payment of {amount:,} exceeds the outstanding balance of {inv.balance:,}.")
    payment_date = payment_date or today()
    if payment_date > today():
        raise ValidationError("Payment date cannot be in the future.")
    payment = Payment(invoice_id=inv.id, payment_date=payment_date, amount=amount,
                      method=method or "Other", reference=reference.strip(), note=note.strip(),
                      recorded_by_id=user.id)
    inv.payments.append(payment)
    inv.amount_paid = inv.amount_paid + amount
    session.flush()
    audit(session, user, "payment", "invoice", inv.id, f"{inv.number}: {amount:,} via {method}")
    return payment


def void_payment(session: Session, user: CurrentUser, payment_id: int, reason: str) -> Payment:
    """Cancel a payment recorded in error (Manager/Admin). It stays on record, marked void."""
    require(user, Perm.VIEW_FINANCIAL_REPORTS, Perm.RECORD_PAYMENTS)
    if not reason.strip():
        raise ValidationError("A reason is required to void a payment.")
    payment = get_or_404(session, Payment, payment_id)
    if payment.voided:
        raise ValidationError("This payment has already been voided.")
    inv = get_or_404(session, Invoice, payment.invoice_id, lock=True)
    payment.voided = True
    payment.voided_at = utcnow()
    payment.voided_by_id = user.id
    payment.void_reason = reason.strip()[:200]
    inv.amount_paid = sum((p.amount for p in inv.payments if not p.voided), Decimal(0))
    session.flush()
    audit(session, user, "void_payment", "invoice", inv.id,
          f"{inv.number}: voided {payment.amount:,} ({reason.strip()})")
    return payment


def cancel_invoice(session: Session, user: CurrentUser, invoice_id: int, reason: str) -> Invoice:
    """Cancel an invoice issued by mistake (Managers/Admins).

    Only an invoice with no payments counted can be cancelled (void its payments first). The
    goods go back to the batches and warehouse they were sent from, the order is marked
    cancelled, and the invoice stays on record with its number, marked CANCELLED, so the
    numbering has no gaps. It no longer counts in sales or money owed."""
    require(user, Perm.CANCEL_INVOICES)
    if not reason.strip():
        raise ValidationError("Give the reason for cancelling the invoice.")
    inv = get_or_404(session, Invoice, invoice_id, lock=True)
    if inv.cancelled_at:
        raise ValidationError(f"{inv.number} is already cancelled.")
    if inv.amount_paid > 0:
        raise ValidationError(f"{inv.number} has payments recorded. Void the payments first "
                              "(Payments, then Void selected payment), then cancel the invoice.")
    order = get_or_404(session, SalesOrder, inv.order_id, lock=True)
    returned = 0
    for line in order.lines:
        for alloc in line.allocations:
            inventory.put_back(session, user, alloc.stock_level_id, alloc.quantity, inv.number,
                               f"Invoice cancelled: {reason.strip()}"[:200])
            returned += alloc.quantity
    inv.cancelled_at = utcnow()
    inv.cancelled_by_id = user.id
    inv.cancel_reason = reason.strip()[:200]
    order.status = SOStatus.CANCELLED
    session.flush()
    audit(session, user, "cancel", "invoice", inv.id,
          f"{inv.number} ({order.number}): {returned} units back in stock. {reason.strip()}")
    return inv
