import asyncio
import json
import logging
import uuid
import weakref
from typing import AsyncIterator

import anyio

from app.agent import conversation as convo
from app.agent.llm_provider import LLMProvider, TextDelta, ToolCall, Usage
from app.agent.prompts import build_system_prompt
from app.agent.tools import ToolContext, execute_tool, tool_schemas
from app.config import get_settings
from app.database.connection import SessionLocal
from app.services import profile_service, order_service
from app.database.runner import db_call

log = logging.getLogger("twiggy.agent")
settings = get_settings()

FALLBACK_EMPTY = "Sorry, I didn't catch that. Could you rephrase?"
FALLBACK_STEPS = "I'm taking too long on this one. Could you rephrase it or break it into smaller steps?"
MAX_TOOL_JSON = 8000

_locks: "weakref.WeakValueDictionary[uuid.UUID, asyncio.Lock]" = weakref.WeakValueDictionary()


def _lock_for(conversation_id: uuid.UUID) -> asyncio.Lock:
    lock = _locks.get(conversation_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[conversation_id] = lock
    return lock



def _prepare(db, user_id, conversation_id, text):
    conv = convo.get_owned(db, user_id, conversation_id)
    profile = profile_service.get_profile(db, user_id)
    usual = order_service.usual_summary(db, user_id)
    msg = convo.add_message(db, conv.id, "user", text)
    if not conv.title:
        conv.title = text[:60]
    convo.touch(db, conv.id)
    db.commit()
    return {"user_seq": msg.seq, "user_message_id": str(msg.id), "state": dict(conv.state or {}),
            "history": convo.load_llm_history(db, conv.id, settings.agent_history_messages),
            "system": build_system_prompt(profile, usual)}


def _persist_round(db, conversation_id, text, calls, results, state):
    convo.add_message(db, conversation_id, "assistant", text or None, tool_calls=calls)
    for call, outcome, llm_json in results:
        convo.add_message(
            db, conversation_id, "tool", llm_json, tool_call_id=call["id"], tool_name=call["function"]["name"],
            data={"ok": outcome.ok, "summary": outcome.summary, "args": _safe_json(call["function"]["arguments"]),
                  "payload": outcome.payload, "error": outcome.error})
    conv = convo.get_owned_by_id(db, conversation_id)
    conv.state = dict(state)
    convo.touch(db, conversation_id)
    db.commit()


def _persist_final(db, conversation_id, text, usage):
    msg = convo.add_message(db, conversation_id, "assistant", text, usage=dict(usage))
    convo.touch(db, conversation_id)
    db.commit()
    return str(msg.id)


def _safe_json(raw: str):
    try:
        return json.loads(raw) if (raw or "").strip() else {}
    except json.JSONDecodeError:
        return {"_unparsed": (raw or "")[:200]}


async def run_turn(provider: LLMProvider, *, user_id: uuid.UUID, conversation_id: uuid.UUID,
                   text: str, explicit: bool = False) -> AsyncIterator[dict]:
    """One user message -> a stream of events: user_message, text, tool_start, tool_result, done | error."""
    lock = _lock_for(conversation_id)
    async with lock:
        prep = await db_call(lambda db: _prepare(db, user_id, conversation_id, text))
        yield {"type": "user_message", "id": prep["user_message_id"]}

        ctx = ToolContext(user_id=user_id, conversation_id=conversation_id, user_seq=prep["user_seq"],
                          user_text=text, explicit=explicit, state=prep["state"])
        messages = [{"role": "system", "content": prep["system"]}] + prep["history"]
        schemas = tool_schemas()
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "llm_calls": 0}

        for _ in range(settings.agent_max_steps):
            parts: list[str] = []
            calls: list[ToolCall] = []
            try:
                async for ev in provider.stream(messages, schemas):
                    if isinstance(ev, TextDelta):
                        parts.append(ev.text)
                        yield {"type": "text", "delta": ev.text}
                    elif isinstance(ev, ToolCall):
                        calls.append(ev)
                    elif isinstance(ev, Usage):
                        usage["prompt_tokens"] += ev.prompt_tokens
                        usage["completion_tokens"] += ev.completion_tokens
                usage["llm_calls"] += 1
            except Exception:
                log.exception("LLM call failed")
                yield {"type": "error", "code": "llm_error",
                       "message": "I couldn't reach my language model just now. Please try again."}
                return

            said = "".join(parts)
            if not calls:
                final = said.strip()
                if not final:
                    final = FALLBACK_EMPTY
                    yield {"type": "text", "delta": final}
                mid = await db_call(lambda db: _persist_final(db, conversation_id, final, usage))
                yield {"type": "done", "message_id": mid, "usage": usage}
                return

            assistant_calls = [{"id": c.id or f"call_{uuid.uuid4().hex[:12]}", "type": "function",
                                "function": {"name": c.name, "arguments": c.arguments or "{}"}} for c in calls]
            messages.append({"role": "assistant", "content": said or None, "tool_calls": assistant_calls})
            results = []
            for call in assistant_calls:
                name, raw = call["function"]["name"], call["function"]["arguments"]
                yield {"type": "tool_start", "id": call["id"], "name": name, "args": _safe_json(raw)}
                outcome = await db_call(lambda db, name=name, raw=raw: execute_tool(db, ctx, name, raw))
                yield {"type": "tool_result", "id": call["id"], "name": name, "ok": outcome.ok,
                       "summary": outcome.summary, "error": outcome.error, "data": outcome.payload}
                llm_json = json.dumps(outcome.llm, ensure_ascii=False, default=str)[:MAX_TOOL_JSON]
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": llm_json})
                results.append((call, outcome, llm_json))
            await db_call(lambda db: _persist_round(db, conversation_id, said, assistant_calls, results,
                                                    dict(ctx.state)))

        yield {"type": "text", "delta": FALLBACK_STEPS}
        mid = await db_call(lambda db: _persist_final(db, conversation_id, FALLBACK_STEPS, usage))
        yield {"type": "done", "message_id": mid, "usage": usage}