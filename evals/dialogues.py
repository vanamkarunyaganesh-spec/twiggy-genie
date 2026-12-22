"""Additional journeys. Each one gets its own empty profile and cart."""


def journeys():
    data = [
        (
            ["something spicy", "biryani"],
            {"dish": "biryani", "min_spice": 4, "first": "clarify", "city": "Hyderabad"},
        ),
        (["masala dosa", "make it two"], {"dish": "masala dosa", "units": 2}),
        (["masala dosa", "swap dosa for idli"], {"dish": "idli"}),
        (["masala dosa and idli", "remove idli"], {"dish": "masala dosa", "units": 1}),
        (["masala dosa and idli", "show cart"], {"both": ["masala dosa", "idli"], "units": 2}),
        (["masala dosa", "yes but make it two"], {"dish": "masala dosa", "units": 2}),
        (["masala dosa", "sure", "show cart"], {"dish": "masala dosa", "weak": True}),
        (
            ["masala dosa under 100", "my budget is 500, get masala dosa"],
            {"dish": "masala dosa", "max_total": 500, "first": "unavailable"},
        ),
        (
            ["masala dosa", "no dairy, get idli instead of dosa"],
            {"dish": "idli", "no_allergen": "dairy"},
        ),
        (
            ["masala dosa", "make it ten"],
            {"dish": "masala dosa", "units": 10, "asks_again_above_2000": True},
        ),
        (
            ["order from Dosa Darbar 58", "show cart"],
            {"restaurant": "R058", "city": "Hyderabad"},
        ),
        (
            ["ek masala dosa, moongphali nahi, 500 ke andar", "show cart"],
            {"dish": "masala dosa", "units": 1, "no_allergen": "peanut", "max_total": 500},
        ),
    ]
    for i, (messages, expected) in enumerate(data, 51):
        profile = dict(
            city=expected.pop("city", "Bengaluru"), diet="veg", allergens=[], budget=4000
        )
        yield dict(
            id=i, profile=profile, text=messages[0], followups=messages[1:], expect=expected
        )
