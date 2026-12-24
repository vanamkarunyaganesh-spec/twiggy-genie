import asyncio
import re

from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.intent import constraints, quantity
from app.agent.matching import bundle, family, target_line
from app.agent.matching import options as matching
from app.agent.planner import Plan, allow_turn, plan_meal
from app.agent.simple import (
    direct_edit,
    quantity_edit,
    recognised,
    restaurant_request,
    simple_order,
)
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
            (last.id, last.items, last.restaurant_id) if last else None,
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
        if len(trace) >= 12:
            raise ToolError("TOOL_LIMIT")
        await emit({"tool": name})
        trace.append(name)
        _, result = await server.call_tool(name, params)
        return result

    async def reply(kind, message, confirmation=None, second=False, **extra):
        if kind == "clarify" and state.get("asked"):
            kind = "guide"
            message = "Try a dish name and a budget, like “masala dosa under ₹400”, or browse the menu."
        if usage["model"] == "menu":
            message = "Menu mode · " + message
        state["asked"] = kind in ("clarify", "guide")
        await asyncio.to_thread(save, uid, state, confirmation, second)
        return dict(kind=kind, message=message, tools=trace, usage=usage, **extra)

    async def eligible(restaurant_id, lines):
        menu = await call(
            "get_menu",
            restaurant_id=restaurant_id,
            exclude_allergens=state.get("exclude_allergens", []),
        )
        allowed = {
            d["id"]
            for d in menu["dishes"]
            if d["allowed"]
            and (not state.get("veg_only") or d["veg_type"] == "veg")
            and (not state.get("jain") or d["jain_friendly"])
            and d["eta_minutes"] <= state.get("max_eta_minutes", 1000000)
        }
        return menu["is_open"] and all(i["dish_id"] in allowed for i in lines)

    async def show():
        data = await call("preview_order", **limits)
        if (
            state.get("veg_only") or state.get("jain") or "max_eta_minutes" in state
        ) and not await eligible(data["restaurant_id"], data["items"]):
            return await reply(
                "blocked",
                "This cart conflicts with your current preferences. Please edit it before checkout.",
            )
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
        waiting = state.pop("quantity_question", None)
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
        context = state.pop("pending_request", {})
        if re.search(r"\b(?:instead|forget|actually|new order)\b", text):
            context = {}
        if text in {"something spicy", "something very spicy", "kuch teekha"}:
            state["pending_request"] = {"min_spice": 4}
            return await reply("clarify", "Which spicy dish or cuisine would you like?")
        named = re.search(r"\b(?:from|at) ([a-z]+(?: [a-z]+){1,4} \d+)\b", text)
        change = quantity_edit(text)
        answer = text.removeprefix("the ").removesuffix(" please")
        if waiting and re.fullmatch(r"[a-z ]{1,60}", answer) and recognised(answer):
            if waiting["version"] != cart["version"]:
                return await reply("blocked", "Your cart changed. Please review it.")
            change = answer, waiting["count"]
        if change:
            name, count = change
            line = target_line(cart, name)
            if not line:
                if not cart["items"]:
                    return await reply(
                        "clarify", "Your cart is empty. Which dish would you like?"
                    )
                state["quantity_question"] = {"count": count, "version": cart["version"]}
                return await reply("clarify", "Which dish would you like me to change?")
            amount = line["quantity"] * 2 if count == "double" else count
            if not 1 <= amount <= 100:
                return await reply("clarify", "What quantity from 1 to 100 would you like?")
            plan = Plan(action="quantity", target=name, quantity=amount)
        else:
            plan = restaurant_request(text, named) if named else direct_edit(text)
        if not plan:
            if not allow_turn(uid):
                return await reply(
                    "rate_limited",
                    "AI request limit reached. Try again in a minute or use the menu.",
                )
            plan = await plan_meal(message, dict(cart, pending_request=context), usage)
        if plan is None:
            plan = simple_order(text)
            if plan is None:
                return await reply(
                    "provider_error",
                    "AI is temporarily unavailable. Try a dish name and quantity or use the menu. Your cart is unchanged.",
                )
            usage.update(model="menu")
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
        # A constrained meal is enough to search.
        # Keep uncertain free-form requests on the clarification path.
        meal = re.fullmatch(
            r"(?:a )?(?:jain|vegetarian|veg) (?:meal|food|lunch|dinner)(?:,? (?:gluten|dairy|peanut|egg)[ -]free)?",
            text,
        )
        if plan.action == "clarify" and not cart["items"] and meal:
            plan = plan.model_copy(
                update={"action": "order", "query": "", "cuisine": "", "items": []}
            )
        if plan.action == "clarify":
            state["pending_request"] = {
                key: getattr(plan, key)
                for key in ("query", "cuisine", "quantity", "min_spice", "max_spice")
            }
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
        target = target_line(cart, plan.target)
        if (edit or swap or plan.action == "remove") and not target:
            return await reply("clarify", "Which dish would you like me to change?")
        n = quantity(text)
        if n is None:
            n = target["quantity"] if swap else plan.quantity
            if re.search(r"\bfor \d+ (people|persons|rupees|rs)\b", text) or text.startswith(
                ("do you ", "do one thing ")
            ):
                n = 1
            elif context.get("quantity") and "quantity" not in plan.model_fields_set:
                n = context["quantity"]
        if not 1 <= n <= 100:
            return await reply("clarify", "What quantity from 1 to 100 would you like?")
        if edit or plan.action == "remove":
            updated = await call(
                "add_to_cart",
                dish_id=target["dish_id"],
                mode="set",
                quantity=n if edit else 0,
                expected_version=cart["version"],
                **limits,
            )
            if not updated["items"]:
                return await reply("empty", "Your cart is now empty.")
            return await show()
        if plan.action == "usual":
            if cart["items"]:
                return await reply(
                    "clarify", "Your cart already has items. Would you like to review it first?"
                )
            if not last or not 1 <= len(last[1]) <= 5:
                return await reply(
                    "clarify",
                    "I couldn't find a recent order of up to five dishes. What would you like?",
                )
            if not await eligible(last[2], last[1]):
                return await reply(
                    "blocked",
                    "Your previous meal is unavailable with these preferences. Your cart is unchanged.",
                )
            lines = [dict(dish_id=x["dish_id"], quantity=x["quantity"]) for x in last[1]]
            await call(
                "add_to_cart",
                **lines[0],
                extras=lines[1:],
                expected_version=cart["version"],
                **limits,
            )
            return await show()
        filters = {
            "min_spice": max(plan.min_spice, context.get("min_spice", 0)),
            "max_spice": min(plan.max_spice, context.get("max_spice", 5)),
        }
        if not plan.query and not plan.items:
            plan.query = context.get("query", "")
            plan.cuisine = plan.cuisine or context.get("cuisine", "")
        if len(plan.items) == 1:
            plan.query = plan.items[0].query
            n = quantity(text) or plan.items[0].quantity
        if state.get("jain"):
            filters["jain_only"] = True
        # A meal description is not a literal dish name. Keep its diet and price filters.
        dish_query = re.sub(
            r"\b(light|simple|healthy|generic|jain|veg|vegetarian|meal|food|lunch|breakfast|dinner|dairy.free)\b",
            "",
            plan.query.casefold(),
        ).strip()
        cuisine = (
            plan.cuisine
            if plan.cuisine
            and (
                plan.cuisine.lower() in text
                or plan.cuisine == "Desserts"
                and re.search(r"dessert|meetha|sweet", text)
            )
            else ""
        )
        if dish_query:
            filters["query"] = plan.query
        elif cuisine:
            filters["cuisine"] = cuisine
        elif re.search(r"\b(lunch|dinner|meal)\b", text):
            filters["meal_only"] = True
        # Search by dish first so the restaurant's top three cannot hide the requested item.
        restaurant = named[1] if named else ""
        if restaurant and plan.query.lower() == restaurant:
            filters.pop("query", None)
        if swap and "less spicy" in text:
            level = target["spice_level"]
            if level <= 1:
                return await reply(
                    "unavailable", "This dish is already at the lowest spice level."
                )
            filters = {
                "max_spice": level - 1,
                "meal_only": True,
                "jain_only": bool(state.get("jain")),
            }
        elif re.search(r"(?<!less )(?<!not )\b(spicy|teekha|tikha)\b", text):
            filters["min_spice"] = max(filters["min_spice"], 4)
        for k in ("exclude_allergens", "max_eta_minutes", "veg_only"):
            if k in state:
                filters[k] = state[k]
        if len(plan.items) > 1:
            if plan.action != "order":
                return await reply("clarify", "Which one dish should I change first?")
            for key in ("query", "cuisine", "meal_only"):
                filters.pop(key, None)
            if "max_total" in limits:
                filters["max_price"] = limits["max_total"]
            lines, reason = await bundle(
                call, plan.items, text, cart, filters, limits.get("max_total"), restaurant
            )
            if not lines:
                return await reply("unavailable", reason + " Your cart is unchanged.")
            await call(
                "add_to_cart",
                **lines[0],
                extras=lines[1:],
                expected_version=cart["version"],
                **limits,
            )
            return await show()
        if "max_total" in limits:
            filters["max_price"] = limits["max_total"] // n
        query = filters.pop("query", "")
        matches = await call(
            "search_restaurants", query=query or restaurant, **filters, limit=20
        )
        options = matching(matches, query, restaurant)
        if not options:
            reason = " ".join(matches["notes"]) or f"No matching dish in {city}."
            if any(k in reason for k in ("budget", "ETA", "spice")):
                reason += " You can change the budget, ETA or spice limit."
            related = family(query)
            if not cart["items"] and not named and (related or cuisine):
                if related:
                    filters["query"] = related
                elif cuisine:
                    filters["cuisine"] = cuisine
                alternatives = await call("search_restaurants", **filters, limit=20)
                for restaurant, dish in matching(alternatives, related or ""):
                    state["alternative"] = {"dish_id": dish["id"], "quantity": n}
                    return await reply(
                        "unavailable",
                        reason
                        + f" Preview {n} × {dish['name']} from {restaurant['name']} for ₹{dish['price'] * n} instead?",
                        alternative=True,
                    )
            return await reply("unavailable", reason + " What else would you like?")
        options.sort(
            key=lambda pair: (-pair[1]["rating"], pair[1]["eta_minutes"], pair[1]["price"])
        )
        if cart["items"] and (not swap or len(cart["items"]) > 1):
            options = [(r, d) for r, d in options if r["id"] == cart["restaurant_id"]]
            if not options:
                return await reply(
                    "clarify",
                    "Your cart is from another restaurant. Which dish should I replace it with?",
                )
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
        if swap and len(cart["items"]) > 1:
            await call(
                "add_to_cart",
                dish_id=target["dish_id"],
                quantity=0,
                mode="set",
                extras=[{"dish_id": d["id"], "quantity": n}],
                expected_version=cart["version"],
                **limits,
            )
        else:
            await call(
                "add_to_cart",
                dish_id=d["id"],
                quantity=n,
                replace_cart=swap,
                expected_version=cart["version"],
                **limits,
            )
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
