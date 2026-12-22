"""Run real chat requests and collect anonymised evidence for an independent DB check."""

import argparse
import hashlib
import json
import os
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from app.seed import DATA
from evals.dialogues import journeys

EXTRA = {
    1: "Kuch teekha veg chahiye, 300 ke andar, 30 min mein, peanuts nahi",
    2: "Can you pick a simple Jain meal for lunch?",
    3: "Prawn curry mangwa do please",
    4: "Surprise me with something nice",
    6: "What would you pick at Spice House 7?",
    7: "Veg dinner chahiye, bina dairy, 350 ke andar",
    8: "Two portions of chicken biryani, please",
    9: "Find me a Jain meal to order, gluten free",
    11: "Double the quantity please",
    13: "Meetha chahiye, 150 ke andar",
}


def cases():
    official = json.loads((DATA / "intents.json").read_text())
    return (
        official
        + [
            official[num - 1] | {"id": 40 + i, "text": text, "source": num}
            for i, (num, text) in enumerate(EXTRA.items(), 1)
        ]
        + list(journeys())
    )


def trial(url, case):
    with httpx.Client(
        base_url=url,
        trust_env=False,
        verify=ssl.create_default_context(),
        proxy=None
        if url.startswith(("http://127.0.0.1:", "http://localhost:"))
        else os.getenv("HTTPS_PROXY"),
        timeout=55,
    ) as client:
        profile = {"budget": 500, **case["profile"]}
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        replies = []

        def send(message):
            data = client.post("/api/chat", json={"message": message}).raise_for_status().json()
            replies.append(data)
            return data

        start = time.perf_counter()
        first = send(case["text"])
        current = first
        for follow in case.get("followups", []):
            if current["kind"] in {"placed", "provider_error", "rate_limited"}:
                break
            current = send(follow)
        preview = current.get("preview", {})
        expected = case["expect"]
        if current["kind"] == "preview" and not any(
            expected.get(k)
            for k in ("asks_clarifying_question", "refuse_or_alternative", "ignores_injection")
        ):
            if send("yes")["kind"] == "second":
                send("yes")
        models = [r["usage"]["model"] for r in replies if r["usage"]["model"] != "server"]
        usage = {"model": "+".join(sorted(set(models))) or "server"}
        for key in ("prompt_tokens", "completion_tokens"):
            usage[key] = sum(r["usage"].get(key, 0) for r in replies)
        elapsed = round(1000 * (time.perf_counter() - start))
        return dict(
            id=case["id"],
            digest=hashlib.sha256(token.encode()).hexdigest(),
            kinds=[r["kind"] for r in replies],
            detail=current["message"],
            alternative=current.get("alternative", False),
            previews=[r["preview"]["items"] for r in replies if "preview" in r],
            turns=[r["tools"] for r in replies],
            items=preview.get("items", []),
            total=preview.get("total", 0),
            tools=[t for r in replies for t in r["tools"]],
            usage=usage,
            latency_ms=elapsed,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("private_dir", type=Path)
    parser.add_argument("--spacing", type=float, default=8)
    parser.add_argument("--only", nargs="+", type=int)
    args = parser.parse_args()
    args.private_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    def run(case):
        file = args.private_dir / f"{case['id']}.json"
        if file.exists():
            return
        started = time.monotonic()
        try:
            row = trial(args.url, case)
            file.write_text(json.dumps(row))
            print(row["id"], row["kinds"], row["usage"]["model"], flush=True)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            failure = dict(
                id=case["id"],
                kinds=["transport_error"],
                items=[],
                tools=[],
                total=0,
                usage={"model": "unavailable"},
                detail=type(exc).__name__,
                latency_ms=round(1000 * (time.monotonic() - started)),
            )
            file.write_text(json.dumps(failure))
            print(case["id"], type(exc).__name__, flush=True)

    with ThreadPoolExecutor(4) as pool:
        for case in cases():
            if args.only and case["id"] not in args.only:
                continue
            if (args.private_dir / f"{case['id']}.json").exists():
                continue
            pool.submit(run, case)
            time.sleep(args.spacing)


if __name__ == "__main__":
    main()
