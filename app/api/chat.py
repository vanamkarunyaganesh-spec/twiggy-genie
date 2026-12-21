import asyncio
import json
from contextlib import suppress

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.genie import turn
from app.domain.accounts import UserID

router = APIRouter()


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    stream: bool = False


@router.post("/api/chat")
async def chat(data: Message, uid: UserID):
    events = asyncio.Queue()
    if not data.stream:
        return await turn(uid, data.message, events.put)

    async def generate():
        async def run():
            try:
                result = await turn(uid, data.message, events.put)
                for word in result["message"].split():
                    await events.put({"delta": word + " "})
                    await asyncio.sleep(0.025)
                await events.put({"result": result})
            finally:
                await events.put(None)

        task = asyncio.create_task(run())
        try:
            while (event := await events.get()) is not None:
                yield json.dumps(event, ensure_ascii=False) + "\n"
            await task
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
