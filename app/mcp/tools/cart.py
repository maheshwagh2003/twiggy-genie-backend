from typing import Annotated

from pydantic import Field

from app.mcp.runner import run_tool
from app.schemas.commerce import CartOut
from app.services import cart_service


def register(mcp) -> None:
    @mcp.tool(
        name="add_to_cart",
        description=("Add a dish to the user's cart. Rejects dishes that violate the user's diet or allergens, "
                     "unavailable dishes, closed restaurants, budget overruns, and mixing restaurants in one cart."),
    )
    async def add_to_cart(
        dish_id: Annotated[str, Field(min_length=1, max_length=10, description="Dish id, e.g. D0001")],
        quantity: Annotated[int, Field(ge=1, le=20)] = 1,
    ) -> CartOut:
        return await run_tool(lambda db, uid: cart_service.add_item(db, uid, dish_id, quantity))

    @mcp.tool(name="view_cart",
              description="Show the user's cart with items, quantities, unit prices, subtotal, charges and total.")
    async def view_cart() -> CartOut:
        return await run_tool(lambda db, uid: cart_service.view_cart(db, uid))