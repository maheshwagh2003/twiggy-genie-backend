import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models import Conversation, Message


def create_conversation(db: Session, user_id: uuid.UUID) -> Conversation:
    conv = Conversation(user_id=user_id, state={})
    db.add(conv)
    db.flush()
    return conv


def get_owned(db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id))
    if conv is None:
        raise NotFoundError("Conversation not found", code="conversation_not_found")
    return conv


def list_conversations(db: Session, user_id: uuid.UUID, limit: int = 30) -> list[Conversation]:
    return list(db.scalars(select(Conversation).where(Conversation.user_id == user_id)
                           .order_by(Conversation.updated_at.desc()).limit(limit)))


def add_message(db: Session, conversation_id: uuid.UUID, role: str, content: str | None = None, **extra) -> Message:
    seq = (db.scalar(select(func.max(Message.seq)).where(Message.conversation_id == conversation_id)) or 0) + 1
    msg = Message(conversation_id=conversation_id, seq=seq, role=role, content=content, **extra)
    db.add(msg)
    db.flush()
    return msg


def touch(db: Session, conversation_id: uuid.UUID) -> None:
    db.execute(update(Conversation).where(Conversation.id == conversation_id).values(updated_at=func.now()))


def list_messages(db: Session, conversation_id: uuid.UUID) -> list[Message]:
    return list(db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)))


def _to_llm(rows: list[Message]) -> list[dict]:
    """Rows -> OpenAI-style messages. A tool-call group is kept only if every call has its result."""
    out: list[dict] = []
    i = 0
    while i < len(rows):
        m = rows[i]
        if m.role == "assistant" and m.tool_calls:
            j = i + 1
            replies = []
            while j < len(rows) and rows[j].role == "tool":
                replies.append(rows[j])
                j += 1
            wanted = {c["id"] for c in m.tool_calls}
            if wanted <= {r.tool_call_id for r in replies}:
                out.append({"role": "assistant", "content": m.content or None, "tool_calls": m.tool_calls})
                out.extend({"role": "tool", "tool_call_id": r.tool_call_id, "content": r.content or ""}
                           for r in replies if r.tool_call_id in wanted)
            i = j
        elif m.role == "tool":
            i += 1  # orphan
        else:
            out.append({"role": m.role, "content": m.content or ""})
            i += 1
    return out


def load_llm_history(db: Session, conversation_id: uuid.UUID, limit: int) -> list[dict]:
    rows = list(db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                           .order_by(Message.seq.desc()).limit(limit)))
    rows.reverse()
    while rows and rows[0].role != "user":   # never start mid tool-exchange
        rows.pop(0)
    return _to_llm(rows)

def get_owned_by_id(db: Session, conversation_id: uuid.UUID) -> Conversation:
    conv = db.get(Conversation, conversation_id)  # ownership was already checked when the turn started
    if conv is None:
        raise NotFoundError("Conversation not found", code="conversation_not_found")
    return conv