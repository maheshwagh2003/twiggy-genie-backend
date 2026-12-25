"""Run from backend/:  python -m app.scripts.llm_check"""
import asyncio
import time

from app.agent.llm_provider import TextDelta, ToolCall, Usage, get_provider

TOOLS = [{"type": "function", "function": {
    "name": "get_weather", "description": "Get the current weather for a city",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]


async def main():
    p = get_provider()
    print(f"provider={p.name} model={p.model}")
    for prompt in ("Say hello in five words.", "What's the weather in Pune right now? Use the tool."):
        print(f"\n> {prompt}")
        t0, first = time.perf_counter(), None
        async for ev in p.stream([{"role": "user", "content": prompt}], TOOLS):
            if first is None:
                first = time.perf_counter() - t0
            if isinstance(ev, TextDelta):
                print(ev.text, end="", flush=True)
            elif isinstance(ev, ToolCall):
                print(f"\n[TOOL CALL] id={ev.id!r} name={ev.name} args={ev.arguments}")
            elif isinstance(ev, Usage):
                print(f"\n[usage] prompt={ev.prompt_tokens} completion={ev.completion_tokens}")
        print(f"[first token {first:.2f}s, total {time.perf_counter() - t0:.2f}s]")


asyncio.run(main())