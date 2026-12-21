import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import orders as o
from app.domain.accounts import (
    Credentials,
    Database,
    Login,
    ProfileInput,
    Signup,
    UserID,
    digest,
    public_profile,
    register,
    sign_in,
    update_profile,
)
from app.models import Order, Profile, Token

router = APIRouter(prefix="/api")


@router.post("/eval/token")
def eval_token(data: ProfileInput, db: Database):
    return register(db, data)


@router.post("/auth/signup")
def signup(data: Signup, db: Database):
    return register(db, data.profile, data)


@router.post("/auth/login")
def login(data: Login, db: Database):
    return sign_in(db, data)


@router.post("/auth/logout")
def logout(auth: Credentials, uid: UserID, db: Database):
    db.query(Token).filter_by(user_id=uid, token_hash=digest(auth.credentials)).delete()
    db.commit()
    return {"success": True}


@router.get("/profile")
def profile(uid: UserID, db: Database):
    return public_profile(db.get(Profile, uid))


@router.put("/profile")
def edit_profile(data: ProfileInput, uid: UserID, db: Database):
    return update_profile(db, uid, data)


@router.get("/cart")
def cart(uid: UserID, db: Database):
    return o.contents(db, uid)


@router.post("/cart")
def add(data: o.Add, uid: UserID, db: Database):
    return o.add(db, uid, data)


@router.post("/orders/preview")
def preview(uid: UserID, db: Database, data: o.Limits | None = None):
    return o.preview(db, uid, data or o.Limits())


@router.post("/orders")
def place(data: o.Place, uid: UserID, db: Database):
    return o.place(db, uid, data)


@router.get("/orders")
def orders(uid: UserID, db: Database):
    return [
        o.describe(x)
        for x in db.scalars(
            select(Order).filter_by(user_id=uid).order_by(Order.placed_at.desc()).limit(20)
        )
    ]


@router.get("/orders/{order_id}")
def track(order_id: str, uid: UserID, db: Database):
    return o.track(db, uid, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, uid: UserID, db: Database):
    return o.track(db, uid, order_id, True)


@router.get("/orders/{order_id}/events")
def events(order_id: str, uid: UserID, db: Database, request: Request):
    o.track(db, uid, order_id)
    bind = db.get_bind()
    db.rollback()

    def read():
        with Session(bind) as session:
            return o.track(session, uid, order_id)

    async def stream():
        previous = None
        while not await request.is_disconnected():
            data = await asyncio.to_thread(read)
            if data["status"] != previous:
                yield "data: " + json.dumps(data) + "\n\n"
                previous = data["status"]
            if previous in ("CANCELLED", "DELIVERED"):
                return
            await asyncio.sleep(3)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
