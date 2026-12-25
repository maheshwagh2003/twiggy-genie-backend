import json
import logging
import uuid
from contextlib import aclosing

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agent import conversation as convo
from app.agent.llm_provider import get_provider
from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.database.connection import get_db
from app.models import User
from app.schemas.chat import MessageOut, SendMessageRequest, SessionOut

from app.agent.orchestrator import run_turn
from app.database.runner import db_call

log = logging.getLogger("twiggy.chat")
router = APIRouter(prefix="/chat", tags=["chat"])

CONFIRM_TEXT = "Yes, please place the order."


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = convo.create_conversation(db, user.id)
    db.commit()
    return conv


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return convo.list_conversations(db, user.id)


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
def get_messages(session_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convo.get_owned(db, user.id, session_id)
    out = []
    for m in convo.list_messages(db, session_id):
        calls = [{"id": c["id"], "name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                 for c in (m.tool_calls or [])] or None
        out.append(MessageOut(id=m.id, seq=m.seq, role=m.role,
                              content=None if m.role == "tool" else m.content,
                              tool_name=m.tool_name, tool_calls=calls, data=m.data, created_at=m.created_at))
    return out


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


async def _stream(events):
    try:
        async with aclosing(events) as it:
            async for ev in it:
                yield _sse(ev)
    except Exception:
        log.exception("chat stream failed")
        yield _sse({"type": "error", "code": "internal_error", "message": "Something went wrong."})


async def _collect(events) -> dict:
    text: list[str] = []
    calls: dict[str, dict] = {}
    order: list[str] = []
    done = None
    async with aclosing(events) as it:
        async for ev in it:
            t = ev["type"]
            if t == "text":
                text.append(ev["delta"])
            elif t == "tool_start":
                text.clear()  # keep only the text written after the last tool round
                calls[ev["id"]] = {"name": ev["name"], "args": ev["args"]}
                order.append(ev["id"])
            elif t == "tool_result":
                calls[ev["id"]].update(ok=ev["ok"], summary=ev["summary"], error=ev["error"], data=ev["data"])
            elif t == "done":
                done = ev
            elif t == "error":
                raise AppError(ev["message"], code=ev["code"], status_code=502)
    return {"message_id": done["message_id"], "message": "".join(text),
            "tool_calls": [calls[i] for i in order], "usage": done["usage"]}


@router.post("/sessions/{session_id}/messages")
async def send_message(session_id: uuid.UUID, body: SendMessageRequest, stream: bool = True,
                       user: User = Depends(get_current_user)):
    """stream=true (default): Server-Sent Events. stream=false: one JSON object (used by evals)."""
    user_id = user.id
    await db_call(lambda db: convo.get_owned(db, user_id, session_id).id)   # 404 before streaming starts
    provider = get_provider()                                               # 503 JSON if the LLM isn't configured
    text, explicit = (CONFIRM_TEXT, True) if body.action == "confirm_order" else (body.content.strip(), False)
    events = run_turn(provider, user_id=user_id, conversation_id=session_id, text=text, explicit=explicit)
    if not stream:
        return await _collect(events)
    return StreamingResponse(_stream(events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})