from typing import Annotated

from pydantic import Field

from app.mcp.runner import parse_uuid, run_tool
from app.schemas.commerce import OrderOut, PreviewOut, TrackOut
from app.services import order_service


def register(mcp) -> None:
    @mcp.tool(
        name="preview_order",
        description=("Preview the current cart: items, total, ETA, and a one-time confirmation_id valid for a few "
                     "minutes. Show this to the user and get their explicit approval BEFORE calling place_order."),
    )
    async def preview_order() -> PreviewOut:
        return await run_tool(lambda db, uid: order_service.preview_order(db, uid))

    @mcp.tool(
        name="place_order",
        description=("Place the order. Requires the confirmation_id returned by preview_order, and only after the "
                     "user explicitly confirmed. Never invent a confirmation_id. If the total is above Rs 2000 the "
                     "call fails with high_value_confirmation_required: ask the user again, then retry with "
                     "confirm_high_value=true."),
    )
    async def place_order(
        confirmation_id: Annotated[str, Field(min_length=10, max_length=200, description="From preview_order")],
        confirm_high_value: Annotated[bool, Field(description="True only if the user explicitly approved a total above Rs 2000")] = False,
    ) -> OrderOut:
        return await run_tool(lambda db, uid: order_service.place_order(db, uid, confirmation_id, confirm_high_value))

    @mcp.tool(name="track_order",
              description="Current status, ETA and status history of an order. Defaults to the latest order.")
    async def track_order(
        order_id: Annotated[str | None, Field(description="Order UUID. Omit for the most recent order.")] = None,
    ) -> TrackOut:
        def go(db, uid):
            oid = parse_uuid(order_id, "order_id") if order_id else order_service.latest_order_id(db, uid)
            return order_service.track_order(db, uid, oid)
        return await run_tool(go)

    @mcp.tool(name="cancel_order",
              description="Cancel an order. Only allowed while its status is PLACED or ACCEPTED.")
    async def cancel_order(
        order_id: Annotated[str, Field(description="Order UUID")],
    ) -> OrderOut:
        return await run_tool(lambda db, uid: order_service.cancel_order(db, uid, parse_uuid(order_id, "order_id")))