from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.catalog import router
from app.api.chat import router as chat
from app.api.commerce import router as commerce
from app.domain.accounts import RuleError
from app.tools import AuthenticatedMCP, server

mcp = server.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with server.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", version="0.2.0", lifespan=lifespan)
app.include_router(router)
app.include_router(commerce)
app.include_router(chat)


DIST = Path(__file__).resolve().parents[1] / "web/dist"
if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def home():
    page = DIST / "index.html"
    return FileResponse(page) if page.is_file() else {"docs": "/docs"}


@app.exception_handler(RuleError)
async def rule_error(request, exc):
    return JSONResponse(status_code=exc.status, content=exc.data)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    error = exc.errors()[0]
    return JSONResponse(
        status_code=422,
        content={
            "code": "INVALID_INPUT",
            "message": error["msg"],
            "hint": "Check " + ".".join(map(str, error["loc"])),
        },
    )


# Preserve the SDK's exact /mcp route without a trailing slash redirect.
app.mount("/", AuthenticatedMCP(mcp))
