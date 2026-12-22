import asyncio
import re

from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.intent import constraints, quantity
from app.agent.planner import plan_meal
from app.db import engine
from app.domain.safety import normalize_allergens
from app.models import ChatSession, Order, Profile
from app.tools import actor, server

YES = {
    "yes",
    "yes please",
    "confirm",
    "go ahead",
    "haan",
    "ha",
    "haan ji",
    "place it",
    "yes, place it",
    "yes place it",
    "yes place the order",
    "confirm order",
}
# Bounded lock stripes serialize rapid replies within a worker. DB checks still guard checkout.
locks = [asyncio.Lock() for _ in range(128)]


def read_state(uid):
    with Session(engine) as db:
        chat = db.get(ChatSession, uid)
        profile = db.get(Profile, uid)
        last = db.scalar(
            select(Order)
            .filter_by(user_id=uid)
            .where(Order.cancelled_at.is_(None))
            .order_by(Order.placed_at.desc())
            .limit(1)
        )
        return (
            dict(chat.constraints) if chat else {},
            chat.pending_confirmation_id if chat else None,
            chat.high_value_ack if chat else False,
            profile.city,
            profile.default_budget,
            (last.id, last.items) if last else None,
        )


def save(uid, state, pending, ack):
    with Session(engine) as db:
        db.merge(
            ChatSession(
                id=uid,
                user_id=uid,
                messages=[],
                constraints=state,
                pending_confirmation_id=pending,
                high_value_ack=ack,
            )
        )
        db.commit()


async def turn(uid, message, emit):
    async with locks[hash(uid) % len(locks)]:
        marker = actor.set(uid)
        try:
            return await respond(uid, message, emit)
        finally:
            actor.reset(marker)


async def respond(uid, message, emit):
    state, pending, ack, city, budget, last = await asyncio.to_thread(read_state, uid)
    text = message.lower().strip().strip(" .!?")
    trace = []
    usage = {"model": "server", "tokens": 0}

    async def call(name, **params):
        if len(trace) >= 6:
            raise ToolError("TOOL_LIMIT")
        await emit({"tool": name})
        trace.append(name)
        _, result = await server.call_tool(name, params)
        return result

    async def reply(kind, message, confirmation=None, second=False, **extra):
        if kind == "clarify" and state.get("asked"):
            kind = "guide"
            message = "Try a dish name and a budget, like “masala dosa under ₹400”, or browse the menu."
        state["asked"] = kind in ("clarify", "guide")
        await asyncio.to_thread(save, uid, state, confirmation, second)
        return dict(kind=kind, message=message, tools=trace, usage=usage, **extra)

    async def show():
        data = await call("preview_order", **limits)
        state["high"] = data["needs_high_value"]
        state["version"] = data["version"]
        items = ", ".join(f"{i['quantity']} × {i['name']}" for i in data["items"])
        warning = " Above your default budget." if data["over_budget"] else ""
        if data["needs_high_value"]:
            warning += " Two approvals required."
        return await reply(
            "preview",
            f"{items} from {data['restaurant_name']} · ₹{data['total']} · {data['eta_minutes']} min.{warning} Place this order?",
            data["confirmation_id"],
            preview=data,
        )

    try:
        offered = state.pop("alternative", None)
        limits = {k: state[k] for k in ("exclude_allergens", "max_total") if k in state}
        if text in {"ok", "okay", "sure", "hmm"} and pending:
            return await reply(
                "confirm_needed",
                "Please say yes to place this order or no to decline.",
                pending,
                ack,
            )
        if text in YES and offered:
            cart = await call("view_cart")
            if cart["version"] != state.get("version") or cart["items"]:
                return await reply("blocked", "Your cart changed. Please review it.")
            await call("add_to_cart", **offered, **limits)
            return await show()
        if text in YES:
            if not pending:
                return await reply("clarify", "Which dish would you like to preview first?")
            try:
                result = await call(
                    "place_order", confirmation_id=pending, confirm_high_value=ack
                )
            except ToolError as exc:
                if "HIGH_VALUE_CONFIRMATION_REQUIRED" not in str(exc):
                    raise
                return await reply(
                    "second",
                    "This order is above ₹2,000. Confirm a second time to place it?",
                    pending,
                    True,
                )
            state.clear()
            return await reply(
                "placed",
                f"Order placed for ₹{result['total']}. I’ll keep you updated.",
                order=result,
            )
        if text in {"no", "no thanks", "nahi"} or (text == "cancel" and (pending or offered)):
            return await reply(
                "declined", "No order placed. Your cart is still available to edit."
            )
        if text in {"new chat", "reset", "start over"}:
            state.clear()
            return await reply(
                "reset", "Search preferences reset. Your saved diet and cart are unchanged."
            )
        if text == "cancel" or re.fullmatch(
            r"(?:please )?(?:track|status|track (?:my |the )?order|order status|cancel (?:my |the )?order)(?: please)?",
            text,
        ):
            if not last:
                return await reply("unavailable", "You have no active orders.", pending, ack)
            result = await call(
                "cancel_order" if "cancel" in text else "track_order", order_id=last[0]
            )
            return await reply(
                "tracking",
                "Order status is " + result["status"].replace("_", " ").lower() + ".",
                pending,
                ack,
                order=result,
            )
        cart = await call("view_cart")
        state["version"] = cart["version"]
        state = constraints(text, state)
        limits = {k: state[k] for k in ("exclude_allergens", "max_total") if k in state}
        if limits.get("max_total") == 0:
            return await reply("unavailable", "There are no free dishes.")
        if text in {"preview", "checkout", "review cart", "show cart", "place order"}:
            return await show()
        choices = state.pop("choices", {})
        if text.startswith("choose "):
            choice = choices.get(text.removeprefix("choose ").upper())
            if not choice or choice["version"] != cart["version"]:
                return await reply(
                    "blocked", "That selection expired. Ask for fresh suggestions."
                )
            await call(
                "add_to_cart", dish_id=choice["id"], quantity=choice["quantity"], **limits
            )
            return await show()
        # A vague request is not consent to choose a dish, even if the model proposed one.
        vague = not re.sub(
            r"\b(please|me|can|you|i|am|hungry|want|order|give|send|get|something|anything|surprise|nice|good|tasty|delicious|food|with|some|kuch|accha|achha|do|bhi|chahiye)\b|[\s,]+",
            "",
            text,
        )
        if vague:
            return await reply("clarify", "Which dish or cuisine would you like?")
        plan = await plan_meal(message, cart, usage)
        if plan is None:
            return await reply(
                "provider_error",
                "Genie’s AI is unavailable. You can still browse, edit your cart and review it manually.",
            )
        try:
            state["exclude_allergens"] = sorted(
                set(state["exclude_allergens"]) | normalize_allergens(plan.exclude_allergens)
            )
        except ValueError:
            return await reply(
                "blocked", "I can’t verify that ingredient. Please check with the restaurant."
            )
        for field in ("max_total", "max_eta_minutes"):
            value = getattr(plan, field)
            if value:
                state[field] = min(value, state.get(field, value))
        for field in ("veg_only", "jain"):
            if getattr(plan, field):
                state[field] = True
        limits = {k: state[k] for k in ("exclude_allergens", "max_total") if k in state}
        if plan.action == "clarify":
            return await reply("clarify", "Which dish or cuisine would you like?")
        if plan.action == "preview":
            return await show()
        if plan.action == "track":
            if not last:
                return await reply("unavailable", "You have no active orders.", pending, ack)
            order = await call("track_order", order_id=last[0])
            return await reply(
                "tracking",
                "Order status is " + order["status"].replace("_", " ").lower() + ".",
                pending,
                ack,
                order=order,
            )
        edit = plan.action == "quantity"
        swap = plan.action == "swap"
        if (edit or swap) and len(cart["items"]) != 1:
            return await reply("clarify", "Which dish would you like me to change?")
        n = quantity(text)
        if n is None:
            n = cart["items"][0]["quantity"] if swap else plan.quantity
        if not 1 <= n <= 100:
            return await reply("clarify", "What quantity from 1 to 100 would you like?")
        if edit and n and not swap:
            await call(
                "add_to_cart",
                dish_id=cart["items"][0]["dish_id"],
                mode="set",
                quantity=n,
                **limits,
            )
            return await show()
        if plan.action == "usual":
            if not last or len(last[1]) != 1 or cart["items"]:
                return await reply("clarify", "Which dish should I use for your usual?")
            item = last[1][0]
            await call(
                "add_to_cart", dish_id=item["dish_id"], quantity=item["quantity"], **limits
            )
            return await show()
        filters = {"min_spice": plan.min_spice, "max_spice": plan.max_spice}
        # A meal description is not a literal dish name. Keep its diet and price filters.
        dish_query = re.sub(
            r"\b(light|simple|healthy|generic|jain|veg|vegetarian|meal|food|lunch|breakfast|dinner|dairy.free)\b",
            "",
            plan.query.casefold(),
        ).strip()
        if dish_query:
            filters["query"] = plan.query
        if plan.cuisine and (
            plan.cuisine.lower() in text or plan.cuisine == "Desserts" or dish_query
        ):
            filters["cuisine"] = plan.cuisine
        named = re.search(r"\bfrom ([a-z ]+ \d+)\b", text)
        if named:
            filters["query"] = named[1]
        if swap and "less spicy" in text:
            level = cart["items"][0]["spice_level"]
            if level <= 1:
                return await reply(
                    "unavailable", "This dish is already at the lowest spice level."
                )
            filters = {"max_spice": level - 1}
        elif re.search(r"(?<!less )(?<!not )\b(spicy|teekha|tikha)\b", text):
            filters["min_spice"] = max(filters["min_spice"], 4)
        if "max_total" in limits:
            filters["max_price"] = limits["max_total"] // n
        elif n > 1:
            filters["max_price"] = budget
        for k in ("exclude_allergens", "max_eta_minutes", "veg_only"):
            if k in state:
                filters[k] = state[k]
        matches = await call("search_restaurants", **filters, limit=20)
        options = [
            (r, d)
            for r in matches["restaurants"]
            for d in r["dishes"]
            if not state.get("jain") or d["jain_friendly"]
        ]
        if not options:
            reason = " ".join(matches["notes"]) or f"No matching dish in {city}."
            if not cart["items"] and not named and ("query" in filters or "cuisine" in filters):
                filters.pop("query", None)
                filters.pop("cuisine", None)
                alternatives = await call("search_restaurants", **filters, limit=20)
                for restaurant in alternatives["restaurants"]:
                    for dish in restaurant["dishes"]:
                        if state.get("jain") and not dish["jain_friendly"]:
                            continue
                        state["alternative"] = {"dish_id": dish["id"], "quantity": n}
                        return await reply(
                            "unavailable",
                            reason
                            + f" Preview {n} × {dish['name']} from {restaurant['name']} for ₹{dish['price'] * n} instead?",
                            alternative=True,
                        )
            return await reply("unavailable", reason)
        options.sort(
            key=lambda pair: (-pair[1]["rating"], pair[1]["eta_minutes"], pair[1]["price"])
        )
        if cart["items"] and not swap:
            options = [(r, d) for r, d in options if r["id"] == cart["restaurant_id"]]
            if not options:
                return await reply(
                    "clarify",
                    "Your cart is from another restaurant. Which dish should I replace it with?",
                )
        if swap and len(cart["items"]) != 1:
            return await reply("clarify", "Which dish should I replace?")
        r, d = options[0]
        if plan.action == "options":
            state["choices"] = {
                dish["id"]: {"id": dish["id"], "quantity": n, "version": cart["version"]}
                for _, dish in options[:3]
            }
            return await reply(
                "options",
                "Here are my picks. Which dish would you like?",
                choices=[dict(dish, restaurant=rest["name"]) for rest, dish in options[:3]],
            )
        await call("add_to_cart", dish_id=d["id"], quantity=n, replace_cart=swap, **limits)
        return await show()
    except ToolError as exc:
        reason = str(exc)
        errors = {
            "BUDGET_EXCEEDED": "That exceeds your budget. Try a smaller quantity.",
            "CART_EMPTY": "Your cart is empty. Which dish would you like?",
            "CART_CHANGED": "Your cart changed. Please ask for a new preview.",
            "CONFIRMATION_EXPIRED": "Your preview expired. Ask for a fresh preview.",
            "CANNOT_CANCEL": "It is too late to cancel this order.",
        }
        return await reply(
            "blocked",
            next(
                (v for k, v in errors.items() if k in reason),
                "I couldn’t complete that safely. Check the cart and your preferences.",
            ),
        )
