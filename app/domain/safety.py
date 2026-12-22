from enum import StrEnum

from app.models import Dish


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"

    @classmethod
    def _missing_(cls, value):
        if value == "non-veg":
            return cls.NONVEG


ALLERGENS = {
    "dairy": ("doodh", "milk", "lactose", "milk products"),
    "gluten": ("wheat",),
    "soy": ("soya", "soybean", "soybeans"),
    "peanut": ("moongphali", "peanuts", "groundnut", "groundnuts"),
    "tree_nut": (
        "kaju",
        "badam",
        "tree nuts",
        "tree nut",
        "treenuts",
        "treenut",
        "almond",
        "almonds",
        "cashew",
        "cashews",
    ),
    "egg": ("anda", "eggs"),
    "shellfish": ("prawn", "prawns", "crab", "crabs", "shrimp", "shrimps", "seafood"),
}


def normalize_allergens(values: list[str]) -> frozenset[str]:
    result = set()
    for value in values:
        key = " ".join(value.casefold().replace("_", " ").replace("-", " ").split())
        if key in {"nut", "nuts"}:
            result.update(("peanut", "tree_nut"))
            continue
        for name, aliases in ALLERGENS.items():
            if key == name or key in aliases:
                result.add(name)
                break
        else:
            raise ValueError("Unknown allergen. Check the supported list.")
    return frozenset(result)


def blocked_reason(dish: Dish, diet: Diet, excluded: frozenset[str]) -> str | None:
    """Callers must merge profile restrictions with normalized request exclusions."""
    allowed = {
        Diet.VEG: dish.veg_type == "veg",
        Diet.JAIN: dish.veg_type == "veg" and dish.jain_friendly,
        Diet.EGGETARIAN: dish.veg_type in {"veg", "egg"},
        Diet.NONVEG: dish.veg_type in {"veg", "egg", "nonveg"},
    }
    if not allowed[diet]:
        return "DIET_VIOLATION"
    if not excluded.isdisjoint(dish.allergens):
        return "ALLERGEN_VIOLATION"
    return None
