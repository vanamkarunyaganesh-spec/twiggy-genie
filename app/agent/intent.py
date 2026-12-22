"""Hard restrictions are extracted separately from the model's proposed action."""

import re

from app.domain.safety import ALLERGENS, normalize_allergens

WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "ten": 10,
    "do": 2,
    "ek": 1,
    "teen": 3,
    "chaar": 4,
    "paanch": 5,
}
UNITS = r"(\d+|" + "|".join(WORDS) + r")\b(?!\s*(?:min|rupees|rs\b|people|persons|ke\b))"
ALIASES = {a for k, v in ALLERGENS.items() for a in (k, *v)} | {"nut", "nuts"}
LABEL = r"\b(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")\b"
GROUP = rf"{LABEL}(?:(?:,\s*(?:and )?|\s+(?:and|or|aur)\s+){LABEL})*"
EXCLUDE = rf"\b(?:without|no|avoid|allergic to|allergy to|exclude|bina|can't eat|cannot eat|can't have)\s+({GROUP})|({GROUP})[- ](?:free|allergy|allergies|nahi)\b"


def quantity(text):
    if re.match(r"do (?:you|we|they|i|one thing)\b", text):
        text = re.sub(r"^do (?:one thing )?", "", text)
    m = re.search(
        r"\b(?:make (?:it|that)|change to|for|quantity|order|get me|add|x)\s+" + UNITS, text
    )
    if not m:
        m = re.match(UNITS, text)
    if m:
        return int(m[1]) if m[1].isdigit() else WORDS[m[1]]


def constraints(text, previous):
    rules = previous.copy()
    text = re.sub(r"(?<=\d),(?=\d)", "", text.replace("’", "'"))
    price = re.search(
        r"(?:under|below|max(?:imum)?|up to|within|budget(?: of| is)?|₹|rs\.?)\s*₹?\s*(\d+)\b(?!\s*min)",
        text,
    )
    if not price:
        price = re.search(r"\b(\d+)\s*(?:rupees|rs\b|ke (?:andar|neeche))", text)
    if price:
        rules["max_total"] = int(price[1])
    if eta := re.search(r"(\d+)\s*min", text):
        rules["max_eta_minutes"] = int(eta[1])
    found = set(rules.get("exclude_allergens", []))
    for before, after in re.findall(EXCLUDE, text):
        found.update(normalize_allergens(re.findall(LABEL, before or after)))
    rules["exclude_allergens"] = sorted(found)
    if re.search(r"(?<!not )(?<!non )(?<!non-)\b(veg|vegetarian|jain|shakahari)\b", text):
        rules["veg_only"] = True
    if "jain" in text:
        rules["jain"] = True
    return rules
