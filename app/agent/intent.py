"""Hard restrictions are extracted separately from the model's proposed action."""

import re

from app.domain.safety import ALLERGENS, normalize_allergens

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
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(
        r"\b(no|without|avoid|allergic to|exclude|bina) ([a-z ]{1,18}?)(?:,| and | or | aur )\s*",
        r"\1 \2, \1 ",
        text,
    )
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
