"""Password reset: emailed single-use tokens, and owner-issued staff resets."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import hash_password
from app.core.config import settings
from app.models import User
from app.models.password_reset import PasswordResetToken
from app.services.auth_service import revoke_all_sessions


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def reset_link(token: str) -> str:
    return f"{settings.frontend_url.rstrip('/')}/reset-password?token={token}"


async def create_reset_token(session: AsyncSession, email: str) -> Optional[tuple[User, str]]:
    """Create a fresh token for an active account; earlier unused ones stop working.

    Returns ``None`` for unknown or inactive accounts (callers must not reveal that).
    """
    user = await session.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        return None
    now = datetime.now(timezone.utc)
    await session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    token = secrets.token_urlsafe(32)
    session.add(PasswordResetToken(
        user_id=user.id,
        token_hash=_hash(token),
        expires_at=now + timedelta(minutes=settings.password_reset_ttl_minutes),
    ))
    await session.commit()
    return user, token


async def reset_password(session: AsyncSession, token: str, new_password: str) -> User:
    """Consume a token and set a new password. Raises ValueError if unusable."""
    now = datetime.now(timezone.utc)
    row = await session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash(token))
        .execution_options(populate_existing=True)
    )
    expires_at = row.expires_at if row else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if row is None or row.used_at is not None or expires_at <= now:
        raise ValueError("Invalid or expired reset token")
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise ValueError("Invalid or expired reset token")

    # Claim the token atomically so two concurrent submissions cannot both win.
    claimed = await session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.id == row.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        raise ValueError("Invalid or expired reset token")
    user.hashed_password = hash_password(new_password)
    user.must_change_password = False
    await session.flush()
    await revoke_all_sessions(session, user)
    await session.commit()
    return user
