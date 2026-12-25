"""Run from anywhere with the server up:
   python -m app.scripts.chat_cli --diet veg --allergens peanut --city Bengaluru --budget 800
Commands: /confirm (press the Confirm button), /quit"""
import argparse
import json
import sys
import uuid

import httpx

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:8000")
ap.add_argument("--diet", default="veg")
ap.add_argument("--allergens", default="")
ap.add_argument("--city", default="Bengaluru")
ap.add_argument("--budget", type=float, default=1000)
args = ap.parse_args()

http = httpx.Client(base_url=args.base, timeout=120)
tokens = http.post("/api/v1/auth/signup", json={
    "email": f"cli-{uuid.uuid4().hex[:8]}@example.com", "password": "Passw0rd!123", "diet": args.diet,
    "allergens": [a for a in args.allergens.split(",") if a], "city": args.city, "default_budget": args.budget}).json()
headers = {"Authorization": f"Bearer {tokens['access_token']}"}
sid = http.post("/api/v1/chat/sessions", headers=headers).json()["id"]
print(f"Twiggy Genie CLI | diet={args.diet} allergens={args.allergens or '-'} city={args.city} budget={args.budget}\n")

while True:
    line = input("you> ").strip()
    if line == "/quit":
        break
    body = {"action": "confirm_order"} if line == "/confirm" else {"content": line}
    if not line:
        continue
    print("genie> ", end="", flush=True)
    with http.stream("POST", f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json=body) as r:
        if r.status_code != 200:
            print(f"[HTTP {r.status_code}] {r.read().decode()}")
            continue
        event = None
        for raw in r.iter_lines():
            if raw.startswith("event: "):
                event = raw[7:]
            elif raw.startswith("data: "):
                d = json.loads(raw[6:])
                if event == "text":
                    print(d["delta"], end="", flush=True)
                elif event == "tool_start":
                    print(f"\n  ⚙ {d['name']}({json.dumps(d['args'], ensure_ascii=False)})", end="")
                elif event == "tool_result":
                    print(f"  ->  {'✔' if d['ok'] else '✖'} {d['summary']}\ngenie> ", end="", flush=True)
                elif event == "error":
                    print(f"\n[error] {d['message']}")
                elif event == "done":
                    u = d["usage"]
                    print(f"\n  [{u['llm_calls']} LLM call(s), {u['prompt_tokens']}+{u['completion_tokens']} tokens]\n")