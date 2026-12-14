"""Shared helpers for the service layer."""
from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import today  # noqa: F401  (re-exported for the services)
from ..models import AuditLog, CompanySettings, DocumentSequence
from ..security import CurrentUser, Perm


class ServiceError(Exception):
    """A business-rule violation that should be shown to the user."""


class PermissionDenied(ServiceError):
    pass


class ValidationError(ServiceError):
    pass


class NotFound(ServiceError):
    pass


class InsufficientStock(ServiceError):
    pass


def require(user: CurrentUser, *perms: Perm) -> None:
    missing = [p for p in perms if not user.can(p)]
    if missing:
        raise PermissionDenied(
            f"Your role ({user.role.label}) is not allowed to do this "
            f"({', '.join(p.value.replace('_', ' ') for p in missing)})."
        )


def get_or_404(session: Session, model, obj_id: int, *, lock: bool = False):
    if lock:
        obj = session.scalars(select(model).where(model.id == obj_id).with_for_update()).first()
    else:
        obj = session.get(model, obj_id)
    if obj is None:
        raise NotFound(f"{model.__name__} #{obj_id} was not found.")
    return obj


def get_settings(session: Session) -> CompanySettings:
    settings = session.scalars(select(CompanySettings).order_by(CompanySettings.id)).first()
    if settings is None:
        settings = CompanySettings(id=1)
        session.add(settings)
        session.flush()
    return settings


def round_money(value: Decimal, decimals: int = 2) -> Decimal:
    exp = Decimal(1).scaleb(-decimals)
    return Decimal(value).quantize(exp, rounding=ROUND_HALF_UP)


def to_decimal(value, field: str = "value") -> Decimal:
    try:
        d = Decimal(str(value).replace(",", "").strip() or "0")
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"{field} must be a number.") from exc
    if not d.is_finite():
        raise ValidationError(f"{field} must be a number.")
    return d


# Long lists show the newest records only; search or filter to reach older ones.
LIST_LIMIT = 5000
# File attachments on customer orders are switched off in 0.2 to save database storage. The code
# stays so they can be switched back on; files already attached stay in the database, unseen.
ATTACHMENTS_ENABLED = False

DOC_PREFIX = {"SO": "SO", "PO": "PO", "INV": "INV", "SR": "SR"}


def next_document_number(session: Session, doc_type: str, on: dt.date | None = None) -> str:
    """Allocate the next number, e.g. ``INV-2026-00001``.

    The sequence row is locked (SELECT ... FOR UPDATE on PostgreSQL) so two
    users saving at the same moment never get the same number.
    """
    year = (on or today()).year
    seq = session.scalars(
        select(DocumentSequence)
        .where(DocumentSequence.doc_type == doc_type, DocumentSequence.year == year)
        .with_for_update()
    ).first()
    if seq is None:
        seq = DocumentSequence(doc_type=doc_type, year=year, next_value=1)
        session.add(seq)
        session.flush()
    value = seq.next_value
    seq.next_value = value + 1
    session.flush()
    return f"{DOC_PREFIX.get(doc_type, doc_type)}-{year}-{value:05d}"


def audit(session: Session, user: CurrentUser | None, action: str, entity: str,
          entity_id: int | None = None, details: str = "") -> None:
    session.add(AuditLog(
        user_id=user.id if user else None, action=action, entity=entity,
        entity_id=entity_id, details=details,
    ))
