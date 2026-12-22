"""Only the test server replaces external inference. Real MCP and checkout still run."""

from app.agent import genie
from app.agent.planner import Plan
from app.main import app as app


async def fake_plan(message, cart, usage):
    text = message.lower()
    if text.startswith("suggest"):
        return Plan(action="options")
    if (
        text == "something nice"
        or "jain food" in text
        or "darbar" in text
        or "spice house" in text
    ):
        return Plan(action="clarify")
    if "make it" in text:
        return Plan(action="quantity")
    if " and " in text and "dosa" in text:
        return Plan(
            action="order",
            items=[
                dict(query="masala dosa"),
                dict(query="coffee" if "coffee" in text else "idli"),
            ],
        )
    if text == "biryani":
        assert cart["pending_request"]["min_spice"] == 4
        return Plan(action="order", query="biryani")
    if text.startswith("swap"):
        return Plan(action="swap", target="idli", query="vada")
    if text.startswith("remove"):
        return Plan(action="remove", target=text.split()[-1])
    if "chicken" in text:
        return Plan(action="order", query="chicken biryani")
    if "dosa" in text:
        return Plan(action="order", query="masala dosa")
    return Plan(action="order")


genie.plan_meal = fake_plan
