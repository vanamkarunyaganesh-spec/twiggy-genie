import asyncio
import re
from datetime import datetime

from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.intent import constraints, model_search, quantity, terms
from app.db import engine
from app.domain.hours import IST
from app.models import ChatSession, Order, Profile
from app.tools import actor, server

YES = {"yes", "yes please", "confirm", "go ahead", "haan", "ha", "haan ji", "place it"}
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
    usage = {"model": "local rules", "tokens": 0}

    async def call(name, **params):
        await emit({"tool": name})
        trace.append(name)
        _, result = await server.call_tool(name, params)
        return result

    async def reply(kind, message, confirmation=None, second=False, **extra):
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
        if text in {"no", "cancel", "no thanks", "nahi"}:
            return await reply(
                "declined", "No order placed. Your cart is still available to edit."
            )
        if text in {"new chat", "reset", "start over"}:
            state.clear()
            return await reply(
                "reset", "Search preferences reset. Your saved diet and cart are unchanged."
            )
        if re.search(r"\b(track|status|cancel (?:my |the )?order)\b", text):
            if not last:
                return await reply(
                    "clarify", "No recent order found. What would you like to eat?"
                )
            result = await call(
                "cancel_order" if text.startswith("cancel") else "track_order", order_id=last[0]
            )
            return await reply(
                "tracking",
                "Order status is " + result["status"].replace("_", " ").lower() + ".",
                order=result,
            )
        if text in {
            "something nice",
            "something",
            "food",
            "hello",
            "hi",
            "kuch accha",
            "anything",
        }:
            return await reply(
                "clarify", "What kind of dish or cuisine are you in the mood for?"
            )
        cart = await call("view_cart")
        if state.get("version") != cart["version"]:
            state.clear()
        state = constraints(text, state)
        limits = {k: state[k] for k in ("exclude_allergens", "max_total") if k in state}
        if limits.get("max_total") == 0:
            return await reply("unavailable", "There are no free dishes.")
        if text in {"preview", "checkout", "review cart", "show cart", "place order"}:
            return await show()
        n = quantity(text)
        if n is not None and not 1 <= n <= 100:
            return await reply("clarify", "What quantity from 1 to 100 would you like?")
        edit = bool(re.search(r"make (?:it|that)|change to|quantity|kar do", text))
        swap = bool(re.search(r"swap|replace|less spicy|instead", text))
        if (edit or swap) and len(cart["items"]) != 1:
            return await reply("clarify", "Which dish would you like me to change?")
        if edit and n and not swap:
            await call(
                "add_to_cart",
                dish_id=cart["items"][0]["dish_id"],
                mode="set",
                quantity=n,
                **limits,
            )
            return await show()
        if "usual" in text or "repeat my order" in text:
            if not last or len(last[1]) != 1 or cart["items"]:
                return await reply("clarify", "Which dish should I use for your usual?")
            item = last[1][0]
            await call(
                "add_to_cart", dish_id=item["dish_id"], quantity=item["quantity"], **limits
            )
            return await show()
        filters = terms(text)
        if swap and " for " in text:
            filters = terms(text.split(" for ")[-1])
        if "less spicy" in text:
            old = cart["items"][0]
            if old["spice_level"] == 0:
                return await reply(
                    "unavailable", "This dish is already at the lowest spice level."
                )
            filters = {"max_spice": old["spice_level"] - 1}
        if not filters and not any(
            w in text
            for w in (
                "lunch",
                "dinner",
                "breakfast",
                "meal",
                "veg",
                "jain",
                "under",
                "kuch",
                "suggest",
                "surprise",
                "light",
                "min",
                "food",
                "recommend",
            )
        ):
            filters = await model_search(message, usage)
            if not filters:
                return await reply(
                    "clarify", "Which dish, cuisine or budget should I search for?"
                )
        if "breakfast" in text or ("suggest" in text and datetime.now(IST).hour < 11):
            filters.setdefault("cuisine", "South Indian")
        n = n or (cart["items"][0]["quantity"] if swap else 1)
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
            return await reply(
                "unavailable",
                f"No matching open restaurant in {city} fits those restrictions. Would you like a different dish?",
            )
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
        if re.search(r"\b(show|find|browse|options|suggest|recommend|list)\b", text):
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
