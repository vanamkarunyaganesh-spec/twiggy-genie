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
SEPARATOR = r"(?:,\s*(?:(?:and|or|aur)\s+)?|\s+(?:and|or|aur)\s+|\s*[&/]\s*)"
GROUP = rf"{LABEL}(?:{SEPARATOR}{LABEL})*"
EXCLUDE = (
    rf"\b(?:without|no|avoid|allergic to|allergy to|exclude|bina|(?:can't|cannot) (?:eat|have))\s+({GROUP})"
    rf"|({GROUP})[- ](?:free|allergy|allergies|nahi)\b"
)
PRICE = (
    r"(?:\b(?:under|below|max(?:imum)?|up to|within|no more than|at most|"
    r"(?:my )?budget(?: of| is|:)?|rs\.?)\s*₹?\s*|₹\s*)(\d+)\b(?!\s*min)"
    r"|\b(\d+)\s*(?:rupees|rs\b|ke (?:andar|neeche))"
)


def normalise_request(text):
    """Use the same currency spelling and whitespace for filtering and menu mode."""
    text = " ".join(text.lower().replace("’", "'").split())
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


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
    text = normalise_request(text)
    prices = [int(prefix or suffix) for prefix, suffix in re.findall(PRICE, text)]
    if prices:
        # A new message can revise a previous cap. Never exceed either limit in one turn.
        rules["max_total"] = min(prices)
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
