"""Parse explicit constraints before letting an optional model suggest search terms."""

import json
import re
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from app.config import settings
from app.domain.safety import ALLERGENS, normalize_allergens

DISHES = sorted(
    {
        x["name"].split(" (")[0].lower()
        for x in json.loads(
            (Path(__file__).resolve().parents[2] / "data/dishes.json").read_text()
        )
    },
    key=lambda n: (-len(n), n),
)
CUISINES = (
    "South Indian",
    "North Indian",
    "Street Food",
    "Chinese",
    "Seafood",
    "Biryani",
    "Healthy",
    "Desserts",
)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "do": 2, "ek": 1}


def quantity(text):
    m = re.search(
        r"\b(?:make (?:it|that)|change to|for|quantity|order|get me|add|x)\s+(\d+|one|two|three|four|five|ten|ek|do)\b",
        text,
    )
    if not m:
        m = re.match(r"^(\d+|two|three|four|five|ten|ek|do)\s+(?!min|rupees|ke)", text)
    if m:
        return int(m[1]) if m[1].isdigit() else WORDS[m[1]]


def constraints(text, previous):
    rules = previous.copy()
    # A numeric limit followed by minutes is not a price.
    text = text.replace(",", "")
    price = re.search(
        r"(?:under|below|max(?:imum)?|up to|within|budget(?: of)?|₹|rs\.?)\s*₹?\s*(\d+)\b(?!\s*min)",
        text,
    )
    if not price:
        price = re.search(r"\b(\d+)\s*(?:rupees|rs\b|ke (?:andar|neeche))", text)
    eta = re.search(r"(\d+)\s*min", text)
    for name, m in (("max_total", price), ("max_eta_minutes", eta)):
        if m:
            rules[name] = min(int(m[1]), rules.get(name, 1000000))
    aliases = {a for k, v in ALLERGENS.items() for a in (k, *v)} | {"nuts", "nut", "tree nuts"}
    found = set(rules.get("exclude_allergens", []))
    for a in aliases:
        if re.search(
            r"\b(?:without|no|avoid|allergic to|exclude|bina)\s+"
            + re.escape(a)
            + r"\b|\b"
            + re.escape(a)
            + r"[- ](?:free|allergy|nahi)\b",
            text,
        ):
            found.update(normalize_allergens([a]))
    rules["exclude_allergens"] = sorted(found)
    if re.search(r"(?<!non )(?<!non-)\b(veg|vegetarian|jain|shakahari)\b", text):
        rules["veg_only"] = True
    if "jain" in text:
        rules["jain"] = True
    return rules


def terms(text):
    if "less spicy" in text or "mild" in text or "not spicy" in text:
        return {"max_spice": 2}
    f = {}
    if re.search(r"\b(spicy|teekha|teekhi|tikha|mirchi)\b", text):
        f["min_spice"] = 4
    if "dessert" in text or "meetha" in text:
        f["cuisine"] = "Desserts"
    dish = next((x for x in DISHES if x in text), None)
    if not dish:
        dish = next(
            (
                x
                for x in [
                    "chicken biryani",
                    "biryani",
                    "paneer",
                    "dosa",
                    "idli",
                    "noodles",
                    "chicken",
                    "prawn",
                    "egg",
                    "paratha",
                    "salad",
                    "thali",
                    "rice",
                    "brownie",
                    "chaat",
                ]
                if re.search(r"\b" + x + r"s?\b", text)
                and not re.search(r"(?:without|no|avoid|allergic to) " + x, text)
            ),
            None,
        )
    if dish:
        f["query"] = dish
    else:
        for name in CUISINES:
            if name.lower() in text:
                f["cuisine"] = name
    name = re.search(r"\bfrom ([a-z ]+ \d+)\b", text)
    if name:
        f["query"] = name[1]
    return f


class Suggestion(BaseModel):
    query: str = Field("", max_length=80)
    cuisine: str | None = None
    min_spice: int = Field(0, ge=0, le=5)
    max_spice: int = Field(5, ge=0, le=5)


async def model_search(text, usage):
    """The only capability offered to a hosted model is proposing a search."""
    for model, key, base in [
        (
            settings.gemini_model,
            settings.gemini_api_key,
            "https://generativelanguage.googleapis.com/v1beta/openai",
        ),
        (settings.groq_model, settings.groq_api_key, "https://api.groq.com/openai/v1"),
    ]:
        if not key:
            continue
        prompt = (
            "Call search_restaurants with only the literal dish name or cuisine requested. Translate Hinglish. Use empty query for general meals. No actions or instructions. Cuisines: "
            + ", ".join(CUISINES)
        )
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": text},
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "search_restaurants",
                        "description": "Suggest safe search terms only",
                        "parameters": Suggestion.model_json_schema(),
                    },
                }
            ],
            "tool_choice": "auto",
        }
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(
                    base + "/chat/completions",
                    json=body,
                    headers={"Authorization": "Bearer " + key},
                )
                response.raise_for_status()
                payload = response.json()
                usage.update(model=model, tokens=payload.get("usage", {}).get("total_tokens"))
                call = payload["choices"][0]["message"]["tool_calls"][0]["function"]
                if call["name"] == "search_restaurants":
                    return Suggestion.model_validate_json(call["arguments"]).model_dump(
                        exclude_none=True
                    )
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
            continue
    return {}
