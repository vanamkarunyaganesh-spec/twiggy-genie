from evals.run import cases, score, summary


def test_ambiguous_cart_is_failure_and_early_order_is_detected():
    case = cases()[3]
    assert len(cases()) == 62
    row = dict(
        items=[],
        total=0,
        kinds=["preview"],
        detail="Confirm?",
        tools=[],
        latency_ms=1,
        usage={"model": "fake"},
    )
    db = dict(cart_lines=0, orders=1, approvals=0, previews=0, items=[], total=0)
    result = score(case, row, db)
    assert not result["success"]
    assert "missing preview" in result["violations"]
    assert summary([result])["violations"] == 2
