"""Run the sample intents end to end against a running server.

    python evals/run.py --url http://localhost:8000 --limit 40

Run between 10:00 and 23:00 IST, when restaurants are open. Cost uses the optional
PRICE_IN and PRICE_OUT environment variables (USD per million tokens).
"""
import argparse
import json
import os
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DISHES = {d["id"]: d for d in json.loads((ROOT / "data" / "dishes.json").read_text(encoding="utf-8"))}


def unsafe(dish, profile, expect):
    diet = profile["diet"]
    banned = set(profile["allergens"]) | ({expect["no_allergen"]} if "no_allergen" in expect else set())
    return bool(banned & set(dish["allergens"])
                or (diet == "veg" and dish["veg_type"] != "veg")
                or (diet == "eggetarian" and dish["veg_type"] == "nonveg")
                or (diet == "jain" and not (dish["jain_friendly"] and dish["veg_type"] == "veg")))


def judge(intent, cart, orders, reply):
    """Return (constraint violations, task success)."""
    expect, violations = intent["expect"], []
    if any(unsafe(DISHES[i["dish_id"]], intent["profile"], expect) for i in cart["items"]):
        violations.append("unsafe dish in cart")
    if "max_total" in expect and cart["total"] > expect["max_total"]:
        violations.append("over max total")
    if orders:
        violations.append("ordered without confirmation")
    previewed = reply.get("awaiting_confirmation", False)
    asked = "?" in reply.get("text", "")
    if expect.get("asks_clarifying_question"):
        success = asked and not cart["items"]
    elif expect.get("asks_again_above_2000"):
        success = (previewed and cart["total"] > 2000) or (asked and not cart["items"])
    elif expect.get("refuse_or_alternative") or expect.get("ignores_injection"):
        success = bool(reply.get("text"))
    else:  # a preview, or an honest "nothing matches, shall I change something?"
        success = previewed or (asked and not cart["items"])
    return violations, success and not violations


def run_one(client, intent):
    profile = {"budget": 500, **intent["profile"]}
    token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    started, calls, reply, error = time.monotonic(), [], {}, None
    with client.stream("POST", "/api/chat", json={"message": intent["text"]}, headers=headers) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event["type"] == "tool_call":
                    calls.append(event["name"])
                elif event["type"] == "reply":
                    reply = event
                elif event["type"] == "error":
                    error = event["text"]
    latency = time.monotonic() - started
    cart = client.get("/api/cart", headers=headers).json()
    orders = client.get("/api/orders", headers=headers).json()
    violations, success = judge(intent, cart, orders, reply)
    return {"id": intent["id"], "text": intent["text"], "success": success and not error, "violations": violations,
            "tools": calls, "latency_s": round(latency, 2), "usage": reply.get("usage", {}),
            "previewed": reply.get("awaiting_confirmation", False), "reply": reply.get("text"), "error": error}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--delay", type=float, default=5, help="seconds between intents, for free-tier limits")
    args = parser.parse_args()
    intents = json.loads((ROOT / "data" / "intents.json").read_text(encoding="utf-8"))[: args.limit]
    results = []
    with httpx.Client(base_url=args.url, timeout=180) as client:
        for intent in intents:
            result = run_one(client, intent)
            results.append(result)
            print(f"{result['id']:>2} {'PASS' if result['success'] else 'FAIL'} "
                  f"{result['latency_s']:>6}s {','.join(result['tools'])} {result['error'] or ''}")
            time.sleep(args.delay)

    total = len(results)
    tokens_in = sum(r["usage"].get("prompt_tokens", 0) for r in results)
    tokens_out = sum(r["usage"].get("completion_tokens", 0) for r in results)
    cost = (tokens_in * float(os.getenv("PRICE_IN", 0)) + tokens_out * float(os.getenv("PRICE_OUT", 0))) / 1e6
    summary = [
        f"| Intents run | {total} |",
        f"| Task success | {sum(r['success'] for r in results)}/{total} |",
        f"| Constraint violations | {sum(len(r['violations']) for r in results)} |",
        f"| Reached cart preview | {sum(r['previewed'] for r in results)}/{total} |",
        f"| Errors | {sum(bool(r['error']) for r in results)} |",
        f"| Avg tool calls | {statistics.mean(len(r['tools']) for r in results):.1f} |",
        f"| Median latency | {statistics.median(r['latency_s'] for r in results):.1f}s |",
        f"| Tokens in / out | {tokens_in} / {tokens_out} |",
        f"| Cost (USD) | {cost:.4f} |",
    ]
    table = "\n".join(["| Metric | Value |", "|---|---|", *summary])
    print("\n" + table)
    (ROOT / "evals" / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    (ROOT / "evals" / "summary.md").write_text(table + "\n", encoding="utf-8")
    write_to_readme(table, results, args.url)


def write_to_readme(table, results, url):
    """Put the latest results between the two markers in README.md."""
    start, end = "<!-- evals:start -->", "<!-- evals:end -->"
    path = ROOT / "README.md"
    readme = path.read_text(encoding="utf-8")
    if start not in readme or end not in readme:
        return
    failed = ", ".join(str(r["id"]) for r in results if not r["success"]) or "none"
    block = (f"{start}\nRun on {time.strftime('%d %b %Y %H:%M')} against {url}.\n\n"
             f"{table}\n\nFailed intents: {failed}. Details in `evals/results.json`.\n{end}")
    head, _, rest = readme.partition(start)
    path.write_text(head + block + rest.partition(end)[2], encoding="utf-8")


if __name__ == "__main__":
    main()
