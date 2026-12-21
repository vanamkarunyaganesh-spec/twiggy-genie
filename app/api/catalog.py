from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.domain.hours import IST
from app.domain.search import Preferences, SearchFilters, get_menu, search_restaurants

router = APIRouter()
Database = Annotated[Session, Depends(get_db)]


def clock():
    return datetime.now(IST)


Now = Annotated[datetime, Depends(clock)]


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/restaurants")
def restaurants(filters: Annotated[SearchFilters, Query()], db: Database, now: Now):
    return search_restaurants(db, filters, now, settings.enforce_open_hours)


@router.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, prefs: Annotated[Preferences, Query()], db: Database, now: Now):
    result = get_menu(db, restaurant_id, prefs, now, settings.enforce_open_hours)
    if result is None:
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "Restaurant not found",
                "hint": "Use a restaurant ID from search.",
            },
        )
    return result
