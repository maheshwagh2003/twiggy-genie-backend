import uuid
import json
import asyncio

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models import User
from app.schemas.commerce import OrderOut, PlaceOrderRequest, PreviewOut, TrackOut
from app.services import order_service
from app.database.runner import db_call

from fastapi.responses import StreamingResponse


STREAM_POLL_SECONDS = 4
STREAM_MAX_SECONDS = 3600
_TERMINAL = ("DELIVERED", "CANCELLED")

router = APIRouter(prefix="/orders", tags=["orders"])

@router.get("/{order_id}/stream")
async def stream_order(order_id: uuid.UUID, user: User = Depends(get_current_user)):
    """Server-Sent Events: one `status` event whenever the status or ETA changes, then `done`."""
    uid = user.id
    snap = await db_call(lambda db: order_service.track_order(db, uid, order_id))   # 404 before streaming

    async def gen(snap=snap):
        last, waited = None, 0
        while True:
            sig = (snap.status, snap.remaining_minutes)
            if sig != last:
                last = sig
                yield "event: status\ndata: " + json.dumps({"type": "status", **snap.model_dump(mode="json")}) + "\n\n"
            if snap.status in _TERMINAL or waited >= STREAM_MAX_SECONDS:
                yield 'event: done\ndata: {"type": "done"}\n\n'
                return
            await asyncio.sleep(STREAM_POLL_SECONDS)
            waited += STREAM_POLL_SECONDS
            yield ": ping\n\n"  # keeps proxies from closing an idle stream
            snap = await db_call(lambda db: order_service.track_order(db, uid, order_id))

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/preview", response_model=PreviewOut)
def preview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.preview_order(db, user.id)


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place(body: PlaceOrderRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.place_order(db, user.id, body.confirmation_id, body.confirm_high_value)


@router.get("", response_model=list[OrderOut])
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.list_orders(db, user.id)


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.get_order(db, user.id, order_id)


@router.get("/{order_id}/track", response_model=TrackOut)
def track(order_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.track_order(db, user.id, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.cancel_order(db, user.id, order_id)