"""Small, explicit commands and a restricted parser for provider outages."""

import json
import re
from functools import cache

from app.agent.intent import EXCLUDE, PRICE, WORDS, constraints, normalise_request
from app.agent.planner import Item, Plan
from app.domain.search import words
from app.seed import DATA

COUNT = r"(?:\d+|" + "|".join(WORDS) + ")"


def units(value):
    return int(value) if value.isdigit() else WORDS[value]


def restaurant_request(text, match):
    """Separate explicit orders from read-only restaurant recommendations."""
    before, after = text[: match.start()].strip(), text[match.end() :].strip(" ,")
    if after == "please":
        after = ""
    if before == "order" and after in {"", "whatever they recommend"}:
        return Plan(action="order")
    if after:
        return None
    if before in {"what would you pick", "what do you recommend", "suggest something"}:
        return Plan(action="options")
    if before.startswith(("order ", "get me ", "show me ", "suggest ", "do you have ")):
        plan = simple_order(before)
        if plan and (plan.query or plan.items):
            return plan
    return None


def quantity_edit(text):
    """Return the requested line and absolute count, or 'double' for a relative edit."""
    text = re.sub(r"^(?:yes[ ,]+but |please )", "", text).removesuffix(" please")
    match = re.fullmatch(r"(?:make (?:it|that)|change to) (" + COUNT + r")", text)
    hindi = re.fullmatch(r"(" + COUNT + r") kar do", text)
    if match or hindi:
        return "", units((match or hindi)[1])
    named = re.fullmatch(
        r"(?:set|change|make) (?:the )?([a-z ]{1,60}?) (?:to )?(" + COUNT + r")", text
    )
    if named and recognised(named[1]):
        return named[1], units(named[2])
    if double := re.fullmatch(r"double (?:the )?([a-z ]{1,60})", text):
        name = double[1]
        if name in {"it", "that", "quantity"}:
            return "", "double"
        if recognised(name):
            return name, "double"
    return None


def direct_edit(text):
    """Route only complete, unambiguous cart commands without spending a model call."""
    if re.fullmatch(
        rf"(?:reorder|(?:order )?my usual|same as last time)(?: (?:{PRICE}))?", text
    ):
        return Plan(action="usual")
    cleaned = without_filters(text)
    swap = re.fullmatch(
        r"(?:swap|replace) (?:the )?([a-z ]{1,60}) (?:for|with) ([a-z ]{1,60})", cleaned
    )
    if swap and recognised(swap[1]) and recognised(swap[2]):
        return Plan(action="swap", target=swap[1], query=swap[2])
    instead = re.fullmatch(
        r"(?:(?:get|give|order)(?: me)? )?([a-z ]{1,60}) instead of (?:the )?([a-z ]{1,60})",
        cleaned,
    )
    if instead and recognised(instead[1]) and recognised(instead[2]):
        return Plan(action="swap", target=instead[2], query=instead[1])
    if remove := re.fullmatch(r"remove (?:the )?([a-z ]{1,60})", text):
        return Plan(action="remove", target=remove[1])
    return None


@cache
def catalogue_names():
    # Only names are used for recognition. Prices and eligibility always come from MCP.
    return {
        frozenset(words(dish["name"].split(" (")[0]))
        for dish in json.loads((DATA / "dishes.json").read_text())
    }


def recognised(query):
    return bool(query.strip()) and any(words(query) <= name for name in catalogue_names())


def without_filters(text):
    """Remove only restrictions the independent parser has already captured."""
    text = normalise_request(text)
    rules = constraints(text, {})
    prices = re.findall(PRICE, text)
    if len(prices) > 1 or (prices and "max_total" not in rules):
        return ""
    text = re.sub(PRICE, " ", text)
    if "max_eta_minutes" in rules:
        text = re.sub(
            r"\b(?:that arrives )?(?:in |within |under )?\d+\s*min(?:ute)?s?(?: mein)?\b",
            " ",
            text,
        )
    if rules["exclude_allergens"]:
        text = re.sub(r"(?:\bi am |\bi'm )?(?:" + EXCLUDE + r")", " ", text)
    if rules.get("veg_only"):
        text = re.sub(r"\b(?:i'm|i am) (?:veg|vegetarian)\b", " ", text)
    text = re.sub(r"\b(?:please|chahiye|mangwa do)\b", " ", text)
    return " ".join(text.strip(" ,").split())


def simple_order(text):
    """Every word must belong to a recognized item, quantity, filter or polite phrase."""
    text = without_filters(text)
    browse = bool(re.match(r"^(suggest|show me|do you have) ", text))
    action = "options" if browse else "order"
    text = re.sub(
        r"^(?:order|get me|get|find me|can you pick|i want|mujhe|add|suggest|show me|do you have) ",
        "",
        text,
    )
    if not text:
        return None
    if text in {"dessert", "meetha", "something sweet", "a dessert"}:
        return Plan(action=action, cuisine="Desserts")
    if re.fullmatch(
        r"(?:a )?(?:(?:light|filling|simple) )?(?:(?:jain|vegetarian|veg) )?"
        r"(?:lunch|dinner|breakfast|snack|(?:meal|food)(?: for (?:lunch|dinner|breakfast))?)(?: to order)?",
        text,
    ):
        return Plan(action=action)
    if re.fullmatch(r"(?:something|kuch) (?:spicy|teekha|tikha)(?: veg)?", text):
        return Plan(action=action, min_spice=4)
    cuisine = re.fullmatch(
        r"(?:a )?(chinese|south indian|north indian) (?:food|breakfast|lunch|dinner)", text
    )
    if cuisine:
        return Plan(action=action, cuisine=cuisine[1].title())
    if re.match(rf"{COUNT} ", text):
        text = re.sub(r" for (?:the|my|our) (?:office|team|family)$", "", text)
    if suffix := re.fullmatch(r"([a-z ]+) for (" + COUNT + r")", text):
        text = suffix[2] + " " + suffix[1]
    text = re.sub(r"^(" + COUNT + r") portions? of ", r"\1 ", text)
    items = []
    for part in re.split(r"\s+(?:and|aur|plus)\s+|,\s*", text):
        match = re.fullmatch(r"(?:(" + COUNT + r"|a|an) )?([a-z ]{1,60})", part)
        if not match:
            return None
        n = 1 if match[1] in (None, "a", "an") else units(match[1])
        query = match[2].strip()
        if not 1 <= n <= 100 or not query or not recognised(query):
            return None
        items.append(Item(query=query, quantity=n))
    if len(items) == 1:
        return Plan(action=action, **items[0].model_dump())
    if not browse and len(items) <= 5:
        return Plan(action="order", items=items)
    return None
