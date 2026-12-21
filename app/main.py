from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.catalog import router

app = FastAPI(title="Twiggy Genie", version="0.1.0")
app.include_router(router)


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
