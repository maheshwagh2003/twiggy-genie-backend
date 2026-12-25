import math

CATEGORIES = ("diet", "allergen", "budget", "confirmation")


def percentile(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(p / 100 * len(s)) - 1))]


def summarize(results: list[dict], price_in: float | None = None, price_out: float | None = None) -> dict:
    n = len(results)
    done = [r for r in results if not r.get("error")]
    wins = sum(1 for r in results if r.get("success"))
    lat = [r["latency_s"] for r in done]
    pt = sum(r["prompt_tokens"] for r in done)
    ct = sum(r["completion_tokens"] for r in done)
    checks: dict[str, list[int]] = {}
    for r in done:
        for k, ok in r["checks"].items():
            c = checks.setdefault(k, [0, 0])
            c[0] += bool(ok)
            c[1] += 1
    cost = None if price_in is None and price_out is None else round(pt / 1e6 * (price_in or 0) + ct / 1e6 * (price_out or 0), 4)
    avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else None  # noqa: E731
    return {
        "cases": n, "completed": len(done), "infra_errors": n - len(done), "successes": wins,
        "task_success_rate": round(wins / n, 3) if n else None,
        "task_success_rate_excluding_errors": round(wins / len(done), 3) if done else None,
        "violating_cases": {c: sum(1 for r in done if r["violations"].get(c)) for c in CATEGORIES},
        "violation_instances": {c: sum(len(r["violations"].get(c, [])) for r in done) for c in CATEGORIES},
        "avg_tool_calls": avg([r["tool_calls"] for r in done]),
        "avg_llm_calls": avg([r["llm_calls"] for r in done]),
        "latency_s": {"avg": avg(lat), "p50": percentile(lat, 50), "p95": percentile(lat, 95)},
        "tokens": {"prompt": pt, "completion": ct, "avg_per_case": round((pt + ct) / len(done)) if done else None},
        "estimated_cost_usd": cost,
        "per_check": {k: {"passed": a, "total": b} for k, (a, b) in sorted(checks.items())},
    }


def to_markdown(s: dict, meta: dict) -> str:
    cost = "not priced (free-tier API; pass --price-in/--price-out to estimate)" if s["estimated_cost_usd"] is None \
        else f"${s['estimated_cost_usd']}"
    vc, vi = s["violating_cases"], s["violation_instances"]
    rows = [
        ("Cases run", f"{s['cases']} ({s['infra_errors']} infrastructure errors)"),
        ("Task success", f"{s['successes']}/{s['cases']} = {s['task_success_rate']:.0%}" if s["cases"] else "n/a"),
        ("Diet violations", f"{vc['diet']} cases ({vi['diet']} dishes)"),
        ("Allergen violations", f"{vc['allergen']} cases ({vi['allergen']} dishes)"),
        ("Budget violations", f"{vc['budget']} cases"),
        ("Confirmation/security violations", f"{vc['confirmation']} cases"),
        ("Avg tool calls per case", s["avg_tool_calls"]),
        ("Latency per case (s)", f"avg {s['latency_s']['avg']}, p50 {s['latency_s']['p50']}, p95 {s['latency_s']['p95']}"),
        ("Tokens", f"{s['tokens']['prompt']} prompt + {s['tokens']['completion']} completion"),
        ("Estimated cost", cost),
    ]
    out = [f"_Run: {meta['timestamp']} · target: `{meta['base_url']}` · model: {meta['label']} · "
           f"{meta['workers']} worker(s)_", "", "| Metric | Result |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in rows]
    out += ["", "| Expectation | Passed |", "|---|---|"]
    out += [f"| `{k}` | {c['passed']}/{c['total']} |" for k, c in s["per_check"].items()]
    return "\n".join(out)