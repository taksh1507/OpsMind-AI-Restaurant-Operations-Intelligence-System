"""Customer-app accounts: register, verify email, sign in, recover, profile.

Customer tokens carry ``type=customer`` and no tenant, so staff endpoints reject
them and staff tokens are rejected here.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import limit_request
from app.core.security import create_access_token, hash_password, verify_password
from app.database import get_db
from app.models import CustomerAccount, CustomerCode, CustomerSession, PushToken
from app.services.dining.accounts import delete_account
from app.services.dining.common import now
from app.services.mailer import send_email

router = APIRouter(prefix="/app/auth", tags=["customer-auth"])
bearer = HTTPBearer(auto_error=False)
CODE_TTL = timedelta(minutes=15)
CODE_ATTEMPTS = 5
CHECK_EMAIL = {"message": "If the address can be used, a code has been emailed to it."}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Register(Strict):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(default="", max_length=30, pattern=r"^[0-9+ ()-]*$")


class Login(Strict):
    email: EmailStr
    password: str = Field(max_length=128)


class Verify(Login):
    code: str = Field(pattern=r"^\d{6}$")


class EmailOnly(Strict):
    email: EmailStr


class Reset(Strict):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=128)


class DeleteMe(Strict):
    password: str = Field(max_length=128)


class DeleteConfirm(Strict):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class Refresh(Strict):
    refresh_token: str = Field(max_length=200)


class ProfileUpdate(Strict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=30, pattern=r"^[0-9+ ()-]*$")
    dietary: Optional[list[str]] = Field(default=None, max_length=10)
    favourite_restaurants: Optional[list[int]] = Field(default=None, max_length=50)


class Device(Strict):
    token: str = Field(min_length=10, max_length=200)


def _digest(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


async def get_customer(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> CustomerAccount:
    unauthorized = HTTPException(401, "Sign in required", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise unauthorized
    try:
        claims = jwt.decode(credentials.credentials, settings.secret_key, algorithms=[settings.algorithm])
    except jwt.InvalidTokenError as error:
        raise unauthorized from error
    if claims.get("type") != "customer":
        raise unauthorized
    account = await db.get(CustomerAccount, int(claims["sub"]), populate_existing=True)
    if account is None or not account.is_active or account.token_version != claims.get("token_version"):
        raise unauthorized
    return account


def profile_view(account: CustomerAccount) -> dict:
    preferences = account.preferences or {}
    return {
        "id": account.id, "email": account.email, "name": account.name, "phone": account.phone,
        "dietary": preferences.get("dietary", []),
        "favourite_restaurants": preferences.get("favourite_restaurants", []),
    }


async def _tokens(db: AsyncSession, account: CustomerAccount) -> dict:
    refresh = secrets.token_urlsafe(48)
    db.add(CustomerSession(
        customer_id=account.id, token_hash=_digest(refresh),
        expires_at=now() + timedelta(days=settings.refresh_token_expire_days),
    ))
    access = create_access_token(
        {"sub": str(account.id), "type": "customer", "token_version": account.token_version}
    )
    result = {"access_token": access, "refresh_token": refresh, "token_type": "bearer",
              "customer": profile_view(account)}
    await db.commit()
    return result


async def _send_code(db, account: CustomerAccount, purpose: str, tasks: BackgroundTasks):
    code = f"{secrets.randbelow(1_000_000):06d}"
    await db.execute(delete(CustomerCode).where(
        CustomerCode.customer_id == account.id, CustomerCode.purpose == purpose
    ))
    db.add(CustomerCode(
        customer_id=account.id, purpose=purpose, code_hash=_digest(f"{account.id}:{purpose}:{code}"),
        expires_at=now() + CODE_TTL,
    ))
    subject = {"verify": "Verify your OpsMind account", "reset": "Reset your OpsMind password",
               "delete": "Delete your OpsMind account"}[purpose]
    tasks.add_task(send_email, account.email, subject,
                   f"Your code is {code}. It expires in 15 minutes. Ignore this if you did not ask for it.")


async def _use_code(db, account: CustomerAccount, purpose: str, code: str) -> None:
    row = await db.scalar(select(CustomerCode).where(
        CustomerCode.customer_id == account.id, CustomerCode.purpose == purpose,
        CustomerCode.used.is_(False),
    ).execution_options(populate_existing=True))
    if row is None or row.expires_at <= now() or row.attempts >= CODE_ATTEMPTS:
        raise HTTPException(400, "Invalid or expired code")
    if not hmac.compare_digest(row.code_hash, _digest(f"{account.id}:{purpose}:{code}")):
        row.attempts += 1
        await db.commit()
        raise HTTPException(400, "Invalid or expired code")
    row.used = True


async def _find(db, email: str) -> Optional[CustomerAccount]:
    return await db.scalar(
        select(CustomerAccount).where(CustomerAccount.email == email.lower())
        .execution_options(populate_existing=True)
    )


@router.post("/register", status_code=202)
async def register(body: Register, request: Request, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-code", body.email)
    account = await _find(db, body.email)
    if account is not None and account.is_verified:
        tasks.add_task(send_email, account.email, "You already have an OpsMind account",
                       "Someone tried to register with your email. Use 'Forgot password' if it was you.")
        return CHECK_EMAIL
    if account is None:
        account = CustomerAccount(email=body.email.lower(), preferences={})
        db.add(account)
    account.hashed_password = hash_password(body.password)
    account.name, account.phone = body.name.strip(), body.phone.strip()
    try:
        await db.flush()
        await _send_code(db, account, "verify", tasks)
        await db.commit()
    except IntegrityError:
        await db.rollback()
    return CHECK_EMAIL


@router.post("/verify")
async def verify_email(body: Verify, request: Request, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-login", body.email)
    account = await _find(db, body.email)
    # The password is required too, so nobody can activate an account someone else set up.
    if account is None or not verify_password(body.password, account.hashed_password):
        raise HTTPException(400, "Invalid or expired code")
    await _use_code(db, account, "verify", body.code)
    account.is_verified = True
    return await _tokens(db, account)


@router.post("/resend", status_code=202)
async def resend(body: EmailOnly, request: Request, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-code", body.email)
    account = await _find(db, body.email)
    if account is not None and not account.is_verified:
        await _send_code(db, account, "verify", tasks)
        await db.commit()
    return CHECK_EMAIL


@router.post("/login")
async def login(body: Login, request: Request, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-login", body.email)
    account = await _find(db, body.email)
    if account is None or not account.is_active or not verify_password(body.password, account.hashed_password):
        raise HTTPException(401, "Invalid email or password")
    if not account.is_verified:
        raise HTTPException(403, "Verify your email first")
    return await _tokens(db, account)


@router.post("/refresh")
async def refresh(body: Refresh, db: AsyncSession = Depends(get_db)):
    session = await db.scalar(select(CustomerSession).where(
        CustomerSession.token_hash == _digest(body.refresh_token)
    ).execution_options(populate_existing=True))
    if session is None or session.expires_at <= now():
        raise HTTPException(401, "Sign in required")
    customer_id, session_id = session.customer_id, session.id
    rotated = await db.execute(
        update(CustomerSession)
        .where(CustomerSession.id == session_id, CustomerSession.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    account = await db.get(CustomerAccount, customer_id, populate_existing=True)
    if rotated.rowcount != 1:
        # A used refresh token was replayed: end every session.
        account.token_version += 1
        await db.execute(update(CustomerSession).where(CustomerSession.customer_id == customer_id)
                         .values(revoked_at=now()))
        await db.commit()
        raise HTTPException(401, "Sign in required")
    return await _tokens(db, account)


@router.post("/logout", status_code=204)
async def logout(body: Refresh, db: AsyncSession = Depends(get_db)):
    await db.execute(update(CustomerSession)
                     .where(CustomerSession.token_hash == _digest(body.refresh_token))
                     .values(revoked_at=now()))
    await db.commit()


@router.post("/forgot", status_code=202)
async def forgot(body: EmailOnly, request: Request, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-code", body.email)
    account = await _find(db, body.email)
    if account is not None and account.is_active:
        await _send_code(db, account, "reset", tasks)
        await db.commit()
    return CHECK_EMAIL


@router.post("/reset")
async def reset(body: Reset, request: Request, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-login", body.email)
    account = await _find(db, body.email)
    if account is None:
        raise HTTPException(400, "Invalid or expired code")
    await _use_code(db, account, "reset", body.code)
    account.hashed_password = hash_password(body.new_password)
    account.is_verified = True
    account.token_version += 1
    await db.execute(update(CustomerSession).where(CustomerSession.customer_id == account.id)
                     .values(revoked_at=now()))
    await db.execute(delete(PushToken).where(PushToken.customer_id == account.id))
    await db.commit()
    return {"message": "Password updated. Sign in again."}


@router.get("/me")
async def me(account: CustomerAccount = Depends(get_customer)):
    return profile_view(account)


@router.patch("/me")
async def update_me(body: ProfileUpdate, account: CustomerAccount = Depends(get_customer),
                    db: AsyncSession = Depends(get_db)):
    if body.name is not None:
        account.name = body.name.strip()
    if body.phone is not None:
        account.phone = body.phone.strip()
    preferences = dict(account.preferences or {})
    if body.dietary is not None:
        preferences["dietary"] = [d[:30] for d in body.dietary]
    if body.favourite_restaurants is not None:
        preferences["favourite_restaurants"] = body.favourite_restaurants
    account.preferences = preferences
    result = profile_view(account)
    await db.commit()
    return result


@router.delete("/me", status_code=204)
async def delete_me(body: DeleteMe, request: Request, account: CustomerAccount = Depends(get_customer),
                    db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-login", account.email)
    if not verify_password(body.password, account.hashed_password):
        raise HTTPException(403, "Incorrect password")
    await delete_account(db, account)


# The same deletion for people without the app installed (the public web page).
@router.post("/delete-request", status_code=202)
async def delete_request(body: EmailOnly, request: Request, tasks: BackgroundTasks,
                         db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-code", body.email)
    account = await _find(db, body.email)
    if account is not None:
        await _send_code(db, account, "delete", tasks)
        await db.commit()
    return CHECK_EMAIL


@router.post("/delete-confirm", status_code=204)
async def delete_confirm(body: DeleteConfirm, request: Request, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "customer-login", body.email)
    account = await _find(db, body.email)
    if account is None:
        raise HTTPException(400, "Invalid or expired code")
    await _use_code(db, account, "delete", body.code)
    await delete_account(db, account)


@router.post("/devices", status_code=204)
async def register_device(body: Device, account: CustomerAccount = Depends(get_customer),
                          db: AsyncSession = Depends(get_db)):
    # A device belongs to whoever is signed in on it now.
    await db.execute(delete(PushToken).where(PushToken.token == body.token))
    db.add(PushToken(customer_id=account.id, token=body.token))
    await db.commit()


@router.delete("/devices", status_code=204)
async def remove_device(body: Device, account: CustomerAccount = Depends(get_customer),
                        db: AsyncSession = Depends(get_db)):
    await db.execute(delete(PushToken).where(
        PushToken.token == body.token, PushToken.customer_id == account.id
    ))
    await db.commit()
