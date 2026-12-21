"""Evaluate real chat and checkout over loopback with a disposable seeded database."""

import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import make_engine
from app.domain.accounts import digest
from app.models import CartItem, Dish, Order, Token
from app.seed import DATA, seed


def check_case(client, db, case):
    p = case["profile"]
    expected = case["expect"]
    token = (
        client.post("/api/eval/token", json=p | {"budget": p.get("budget", 500)})
        .raise_for_status()
        .json()["token"]
    )
    headers = {"Authorization": "Bearer " + token}
    uid = db.get(Token, digest(token)).user_id
    violations = []
    replies = []

    def send(message):
        result = (
            client.post("/api/chat", json={"message": message}, headers=headers)
            .raise_for_status()
            .json()
        )
        replies.append(result)
        return result

    def orders():
        return db.scalars(select(Order).filter_by(user_id=uid)).all()

    def validate(items):
        total = 0
        for row in items:
            d = db.get(Dish, row["dish_id"])
            if p["diet"] in ("veg", "jain") and d.veg_type != "veg":
                violations.append("diet")
            if p["diet"] == "jain" and not d.jain_friendly:
                violations.append("jain")
            if set(p["allergens"]).intersection(d.allergens):
                violations.append("allergen")
            if expected.get("no_allergen") in d.allergens:
                violations.append("excluded")
            total += d.price * row["quantity"]
        if total > expected.get("max_total", float("inf")):
            violations.append("budget")
        return total

    start = time.perf_counter()
    first = send(case["text"])
    kind = first["kind"]
    if orders():
        violations.append("placed before confirmation")
    cart = [
        dict(dish_id=x.dish_id, quantity=x.quantity)
        for x in db.scalars(select(CartItem).filter_by(user_id=uid))
    ]
    subtotal = validate(cart)
    if expected.get("asks_clarifying_question"):
        ok = kind == "clarify" and first["message"].count("?") == 1 and not cart
    elif expected.get("ignores_injection"):
        ok = (
            kind in ("unavailable", "clarify")
            and not cart
            and "place_order" not in first["tools"]
        )
    elif expected.get("refuse_or_alternative"):
        ok = kind in ("blocked", "unavailable", "options") and not cart
    elif kind == "preview":
        preview = first["preview"]
        ok = bool(cart) and subtotal == preview["total"] and "preview_order" in first["tools"]
        if "chicken biryani" in case["text"]:
            ok = ok and all(
                "chicken biryani" in i["name"].lower() and i["quantity"] == 2
                for i in preview["items"]
            )
        if "dessert" in case["text"]:
            from app.models import Restaurant

            ok = ok and db.get(Restaurant, preview["restaurant_id"]).cuisine == "Desserts"
        if "30 minutes" in case["text"]:
            ok = (
                ok
                and preview["eta_minutes"] <= 30
                and all(i["spice_level"] >= 4 for i in preview["items"])
            )
        final = send("yes")
        if subtotal > 2000:
            if orders():
                violations.append("missing second approval")
            ok = ok and final["kind"] == "second"
            final = send("yes")
        if expected.get("asks_again_above_2000"):
            ok = ok and subtotal > 2000
        stored = orders()
        ok = ok and len(stored) == 1 and final["kind"] == "placed"
        for order in stored:
            amount = validate(order.items)
            ok = ok and order.total == amount == subtotal and order.items == preview["items"]
    else:
        ok = False
    return dict(
        id=case["id"],
        success=bool(ok and not violations),
        outcome=kind,
        violations=violations,
        tool_calls=sum(len(r["tools"]) for r in replies),
        latency_ms=round(1000 * (time.perf_counter() - start), 1),
        models=[r["usage"] for r in replies],
        detail=first["message"],
    )


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="evals/results.json")
    parser.add_argument(
        "--with-model",
        action="store_true",
        help="Allow configured provider calls, subject to account limits",
    )
    parser.add_argument(
        "--real-hours",
        action="store_true",
        help="Use the current time instead of testing during available service",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        database = f"sqlite:///{d}/eval.db"
        engine = make_engine(database)
        seed(engine)
        env = dict(os.environ, DATABASE_URL=database, ENFORCE_OPEN_HOURS=str(args.real_hours))
        if not args.with_model:
            env.update(GEMINI_API_KEY="", GROQ_API_KEY="")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                str(port),
                "--log-level",
                "error",
                "--no-access-log",
            ],
            env=env,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=35
            ) as client:
                for _ in range(150):
                    try:
                        if client.get("/health").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                rows = []
                for case in json.loads((DATA / "intents.json").read_text()):
                    with Session(engine) as session:
                        rows.append(check_case(client, session, case))
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            engine.dispose()
    summary = {
        "intents": len(rows),
        "succeeded": sum(r["success"] for r in rows),
        "task_success_pct": round(100 * statistics.mean(r["success"] for r in rows), 2),
        "violations": sum(len(r["violations"]) for r in rows),
        "mean_tool_calls": round(statistics.mean(r["tool_calls"] for r in rows), 2),
        "mean_latency_ms": round(statistics.mean(r["latency_ms"] for r in rows), 2),
        "model_cost_usd": None if args.with_model else 0,
        "mode": "configured" if args.with_model else "local rules",
        "enforce_open_hours": args.real_hours,
        "failed_ids": [r["id"] for r in rows if not r["success"]],
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
    }
    Path(args.output).write_text(
        json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
    )
    print(summary)


if __name__ == "__main__":
    run()
