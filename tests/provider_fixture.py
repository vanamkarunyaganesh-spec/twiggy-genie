"""Only the test server replaces external inference. Real MCP and checkout still run."""

from app.agent import genie
from app.agent.planner import Plan
from app.main import app as app


async def fake_plan(message, cart, usage):
    text = message.lower()
    if text.startswith("suggest"):
        return Plan(action="options")
    if text == "something nice":
        return Plan(action="clarify")
    if "make it" in text:
        return Plan(action="quantity")
    if "chicken" in text:
        return Plan(action="order", query="chicken biryani")
    if "dosa" in text:
        return Plan(action="order", query="masala dosa")
    return Plan(action="order")


genie.plan_meal = fake_plan
