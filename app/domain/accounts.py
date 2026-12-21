"""Account operations. A token is returned once, and only its digest is stored."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.geo import canonical_city, city_center
from app.domain.safety import Diet, normalize_allergens
from app.domain.search import city_restaurants
from app.models import Cart, CartItem, Profile, Token, User

hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
Database = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


class RuleError(Exception):
    def __init__(self, code, message, hint="Check the request and try again.", status=400):
        self.data = {"code": code, "message": message, "hint": hint}
        self.status = status
        super().__init__(message)


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    city: str
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=32)
    budget: int = Field(500, gt=0, le=1000000)
    address: str = Field("", max_length=300)

    @field_validator("city")
    @classmethod
    def city_name(cls, v):
        return canonical_city(v)

    @field_validator("allergens")
    @classmethod
    def exclusions(cls, v):
        return sorted(normalize_allergens(v))


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class Signup(Login):
    profile: ProfileInput


def digest(secret):
    return sha256(secret.encode()).hexdigest()


def issue(db, uid):
    secret = token_urlsafe(32)
    db.add(
        Token(
            token_hash=digest(secret),
            user_id=uid,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
    )
    db.commit()
    return {"token": secret}


def identify(db, secret):
    uid = db.scalar(
        select(Token.user_id).where(
            Token.token_hash == digest(secret), Token.expires_at > datetime.now(UTC)
        )
    )
    if not uid:
        raise HTTPException(
            401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}
        )
    return uid


def current_user(db: Database, auth: Credentials):
    return identify(db, auth.credentials if auth else "")


UserID = Annotated[str, Depends(current_user)]


def fields(db, data):
    lat, lng = city_center(city_restaurants(db, data.city))
    return dict(
        city=data.city,
        address=data.address,
        lat=lat,
        lng=lng,
        diet=data.diet.value,
        allergens=data.allergens,
        default_budget=data.budget,
    )


def public_profile(p):
    return dict(
        city=p.city,
        address=p.address,
        diet=p.diet,
        allergens=p.allergens,
        budget=p.default_budget,
    )


def register(db, data, login=None):
    uid = token_urlsafe(16)
    user = User(id=uid, is_eval=not login)
    if login:
        user.email = login.email.casefold()
        user.password_hash = hasher.hash(login.password)
    db.add(user)
    try:
        db.flush()
        db.add(Profile(user_id=uid, **fields(db, data)))
        db.add(Cart(user_id=uid))
        return issue(db, uid)
    except IntegrityError as e:
        db.rollback()
        raise RuleError(
            "ACCOUNT_EXISTS", "Email already registered.", "Try signing in.", 409
        ) from e


def sign_in(db, data):
    user = db.scalar(select(User).where(User.email == data.email.casefold()))
    if user:
        try:
            hasher.verify(user.password_hash, data.password)
            return issue(db, user.id)
        except VerificationError:
            pass
    raise RuleError("LOGIN_FAILED", "Incorrect email or password.", status=401)


def lock_cart(db, uid):
    # In SQLite a write takes the transaction lock. PostgreSQL locks just the cart row.
    if db.get_bind().dialect.name == "sqlite":
        db.query(Cart).filter_by(user_id=uid).update({"version": Cart.version})
    return db.scalar(select(Cart).where(Cart.user_id == uid).with_for_update())


def clear(db, cart):
    db.query(CartItem).filter_by(user_id=cart.user_id).delete()
    cart.restaurant_id = None
    cart.version += 1


def update_profile(db, uid, data):
    cart = lock_cart(db, uid)
    p = db.get(Profile, uid)
    if public_profile(p) != data.model_dump(mode="json"):
        clear(db, cart)
        for k, v in fields(db, data).items():
            setattr(p, k, v)
    db.commit()
    return public_profile(p)
