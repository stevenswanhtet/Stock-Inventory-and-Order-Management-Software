"""User accounts and authentication."""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import User, utcnow
from ..security import CurrentUser, Perm, Role, hash_password, verify_password
from .common import ValidationError, audit, get_or_404, require

MIN_PASSWORD_LENGTH = 8
MAX_FAILED_LOGINS = 5                      # then the account is locked until an Admin unlocks it
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,50}$")


class AuthenticationError(Exception):
    pass


def to_current(user: User) -> CurrentUser:
    return CurrentUser(id=user.id, username=user.username, full_name=user.full_name,
                       role=Role(user.role), department_id=user.department_id)


def authenticate(session: Session, username: str, password: str) -> CurrentUser:
    user = session.scalars(
        select(User).where(func.lower(User.username) == username.strip().lower())
    ).first()
    if user is None:
        raise AuthenticationError("Incorrect username or password.")
    now = utcnow()
    if is_locked(user):
        raise AuthenticationError("Too many wrong passwords: this account is locked. Ask an Admin "
                                  "to unlock it (Users & Roles, Unlock).")
    if not verify_password(password, user.password_hash):
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now
            audit(session, None, "locked", "user", user.id,
                  f"{user.username}: {MAX_FAILED_LOGINS} wrong passwords in a row; locked until an "
                  "Admin unlocks it")
        # The failed attempt must be saved even though sign-in fails.
        session.commit()
        raise AuthenticationError("Incorrect username or password.")
    if not user.active:
        raise AuthenticationError("This account has been disabled. Contact an administrator.")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    audit(session, to_current(user), "login", "user", user.id)
    return to_current(user)


def is_locked(user: User) -> bool:
    return user.locked_until is not None


def unlock_user(session: Session, actor: CurrentUser, user_id: int) -> User:
    require(actor, Perm.MANAGE_USERS)
    user = get_or_404(session, User, user_id)
    if not is_locked(user):
        raise ValidationError(f"{user.username} is not locked.")
    user.failed_logins = 0
    user.locked_until = None
    audit(session, actor, "unlock", "user", user.id, user.username)
    return user


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if password.isdigit() or password.isalpha():
        raise ValidationError("Password must contain both letters and numbers.")


def list_users(session: Session, actor: CurrentUser) -> list[User]:
    require(actor, Perm.MANAGE_USERS)
    return list(session.scalars(select(User).order_by(User.username)))


def _active_admin_count(session: Session, exclude_id: int | None = None) -> int:
    q = select(func.count(User.id)).where(User.role == Role.ADMIN.value, User.active.is_(True))
    if exclude_id is not None:
        q = q.where(User.id != exclude_id)
    return session.scalar(q) or 0


def create_user(session: Session, actor: CurrentUser | None, *, username: str, full_name: str,
                role: Role, password: str, email: str = "",
                must_change_password: bool = True, department_id: int | None = None) -> User:
    """Create a user. ``actor`` may be ``None`` only for first-run bootstrap."""
    if actor is not None:
        require(actor, Perm.MANAGE_USERS)
    username = username.strip()
    if not _USERNAME_RE.match(username):
        raise ValidationError("Username must be 3-50 characters: letters, numbers, '.', '_' or '-'.")
    if not full_name.strip():
        raise ValidationError("Full name is required.")
    exists = session.scalar(select(func.count(User.id)).where(func.lower(User.username) == username.lower()))
    if exists:
        raise ValidationError(f"Username '{username}' is already taken.")
    validate_password(password)
    user = User(username=username, full_name=full_name.strip(), email=email.strip(),
                role=Role(role).value, password_hash=hash_password(password), active=True,
                must_change_password=must_change_password, department_id=department_id)
    session.add(user)
    session.flush()
    audit(session, actor, "create", "user", user.id, f"{username} ({Role(role).label})")
    return user


def update_user(session: Session, actor: CurrentUser, user_id: int, *, full_name: str,
                email: str, role: Role, active: bool, department_id: int | None = ...) -> User:
    require(actor, Perm.MANAGE_USERS)
    user = get_or_404(session, User, user_id)
    if not full_name.strip():
        raise ValidationError("Full name is required.")
    losing_admin = user.role == Role.ADMIN.value and (Role(role) != Role.ADMIN or not active)
    if losing_admin and _active_admin_count(session, exclude_id=user.id) == 0:
        raise ValidationError("There must always be at least one active Admin account.")
    if user.id == actor.id and not active:
        raise ValidationError("You cannot disable your own account.")
    changes = []
    if user.role != Role(role).value:
        changes.append(f"role {user.role} -> {Role(role).value}")
    if user.active != active:
        changes.append("enabled" if active else "disabled")
    user.full_name = full_name.strip()
    user.email = email.strip()
    if department_id is not ... and department_id != user.department_id:
        changes.append(f"department -> {department_id or 'none'}")
        user.department_id = department_id
    user.role = Role(role).value
    user.active = active
    audit(session, actor, "update", "user", user.id, "; ".join(changes))
    return user


def reset_password(session: Session, actor: CurrentUser, user_id: int, new_password: str) -> None:
    require(actor, Perm.MANAGE_USERS)
    user = get_or_404(session, User, user_id)
    validate_password(new_password)
    user.password_hash = hash_password(new_password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None          # resetting the password also unlocks the account
    audit(session, actor, "reset_password", "user", user.id)


def change_own_password(session: Session, actor: CurrentUser, old_password: str,
                        new_password: str) -> None:
    user = get_or_404(session, User, actor.id)
    if not verify_password(old_password, user.password_hash):
        raise ValidationError("Current password is incorrect.")
    validate_password(new_password)
    if old_password == new_password:
        raise ValidationError("New password must be different from the current one.")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    audit(session, actor, "change_password", "user", user.id)


def must_change_password(session: Session, user_id: int) -> bool:
    user = session.get(User, user_id)
    return bool(user and user.must_change_password)


def user_count(session: Session) -> int:
    return session.scalar(select(func.count(User.id))) or 0
