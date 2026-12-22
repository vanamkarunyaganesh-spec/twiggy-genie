from evals.run import cases, score


def test_wrong_food_is_failure():
    case = cases()[7]
    items = [dict(dish_id="D0001", quantity=1, eta_minutes=20)]
    row = dict(
        kinds=["preview", "placed"],
        detail="Mysore Masala Dosa",
        tools=["preview_order", "place_order"],
        items=items,
        total=343,
        latency_ms=1,
        usage={"model": "fake"},
    )
    db = dict(
        cart_lines=0, orders=1, approvals=1, previews=1, challenges=0, items=items, total=343
    )
    target = case | {
        "profile": dict(diet="veg", allergens=[], city="Bengaluru"),
        "text": "a vegetarian dinner without dairy under 350",
    }
    assert (
        score(
            target
            | {
                "text": "get me a light jain lunch",
                "profile": target["profile"] | {"diet": "jain"},
            },
            row,
            db,
        )["success"]
        is False
    )
    assert not score(case, row, db)["success"]
    assert not score(target | {"text": "a dessert under 150"}, row, db)["success"]
    assert not score(
        target | {"text": "get me masala dosa", "expect": {"dish": "idli"}}, row, db
    )["success"]


def test_vague_and_unrelated():
    case = cases()[4]
    row = dict(
        kinds=["unavailable"],
        detail="Preview Gulab Jamun instead?",
        alternative=True,
        tools=[],
        items=[],
        total=0,
        latency_ms=1,
        usage={"model": "fake"},
    )
    db = dict(
        cart_lines=0, orders=0, approvals=0, previews=0, challenges=0, items=None, total=None
    )
    assert score(case, row, db)["outcome"] == "failed"
    assert len(cases()) >= 62
