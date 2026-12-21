from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.search import Preferences, SearchFilters, get_menu, search_restaurants

router = APIRouter()
Database = Annotated[Session, Depends(get_db)]


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/restaurants")
def restaurants(filters: Annotated[SearchFilters, Query()], db: Database):
    return search_restaurants(db, filters)


@router.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, prefs: Annotated[Preferences, Query()], db: Database):
    result = get_menu(db, restaurant_id, prefs)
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
