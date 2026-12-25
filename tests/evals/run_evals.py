"""Run from backend/ with the API up:
    python tests/evals/build_cases.py
    python tests/evals/run_evals.py --base-url http://localhost:8000 --label "nemotron-3.5-lightning" [--limit 3]
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import sys
import time
from pathlib import Path

import httpx
from evaluator import Client, GroundTruth, run_case
from metrics import summarize, to_markdown

HERE = Path(__file__).parent


def norm(i: str) -> str:
    return f"intent-{int(i):02d}" if i.isdigit() else i


def one(base_url, case, gt):
    try:
        return run_case(Client(base_url), case, gt)
    except Exception as e:  # recorded honestly as an infrastructure error, counted as a failure
        return {"id": case["id"], "source": case.get("source", ""), "profile": case["profile"], "success": False,
                "error": f"{type(e).__name__}: {e}"[:400], "checks": {}, "violations": {}, "notes": [],
                "tool_calls": 0, "latency_s": 0, "prompt_tokens": 0, "completion_tokens": 0, "llm_calls": 0, "turns": []}


def update_readme(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8")
    a, b = "<!-- EVAL:START -->", "<!-- EVAL:END -->"
    if a not in text or b not in text:
        print(f"[warn] markers not found in {path}; README not updated")
        return
    head, rest = text.split(a, 1)
    _, tail = rest.split(b, 1)
    path.write_text(f"{head}{a}\n{block}\n{b}{tail}", encoding="utf-8")
    print(f"README updated: {path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--dataset-dir", default="../dataset/raw")
    ap.add_argument("--cases", default=str(HERE / "test_cases.json"))
    ap.add_argument("--out", default=str(HERE / "results.json"))
    ap.add_argument("--ids", help="comma list, e.g. 1,2,multi-01-menu-and-edit")
    ap.add_argument("--source", choices=["intent", "handwritten"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--label", default="unspecified")
    ap.add_argument("--price-in", type=float, help="USD per 1M prompt tokens")
    ap.add_argument("--price-out", type=float, help="USD per 1M completion tokens")
    ap.add_argument("--update-readme", help="path to README.md containing the EVAL markers")
    a = ap.parse_args()

    cases = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    if a.source:
        cases = [c for c in cases if c["source"] == a.source]
    if a.ids:
        wanted = {norm(i.strip()) for i in a.ids.split(",")}
        cases = [c for c in cases if c["id"] in wanted]
    if a.limit:
        cases = cases[: a.limit]
    if not cases:
        sys.exit("no cases selected")

    print(f"waking {a.base_url} ...")
    try:
        httpx.get(f"{a.base_url.rstrip('/')}/health", timeout=150).raise_for_status()
    except Exception as e:
        sys.exit(f"backend not reachable: {e}")
    gt = GroundTruth.load(a.dataset_dir)

    t0, results = time.perf_counter(), []
    with cf.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futures = {pool.submit(one, a.base_url, c, gt): c for c in cases}
        for f in cf.as_completed(futures):
            r = f.result()
            results.append(r)
            tag = "PASS" if r["success"] else ("ERROR" if r["error"] else "FAIL")
            why = r["error"] or "; ".join(k for k, ok in r["checks"].items() if not ok) \
                or "; ".join(f"{c}:{len(x)}" for c, x in r["violations"].items() if x)
            print(f"[{len(results):>2}/{len(cases)}] {tag:<5} {r['id']:<28} {r['latency_s']:>6}s  {why}", flush=True)
    results.sort(key=lambda r: r["id"])

    summary = summarize(results, a.price_in, a.price_out)
    meta = {"timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "base_url": a.base_url, "label": a.label, "workers": a.workers,
            "wall_clock_s": round(time.perf_counter() - t0, 1)}
    Path(a.out).write_text(json.dumps({"meta": meta, "summary": summary, "results": results},
                                      indent=2, ensure_ascii=False), encoding="utf-8")
    md = to_markdown(summary, meta)
    print("\n" + md + f"\n\nfull results: {a.out}")
    if a.update_readme:
        update_readme(Path(a.update_readme), md)


if __name__ == "__main__":
    main()