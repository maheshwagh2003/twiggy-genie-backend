from decimal import Decimal
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError

from app.core.exceptions import AppError
from app.mcp.runner import run_tool
from app.schemas.commerce import RestaurantSearchResult
from app.schemas.common import DietField
from app.services import catalog_service

_diet = TypeAdapter(DietField)


def register(mcp) -> None:
    @mcp.tool(
        name="search_restaurants",
        description=("Search open restaurants. Results are already filtered to dishes that fit the user's diet and "
                     "allergens (a diet argument can only make this stricter). Defaults to the user's city. "
                     "'query' matches restaurant name, cuisine or dish name."),
    )
    async def search_restaurants(
        city: Annotated[str | None, Field(description="City, e.g. Mumbai. Defaults to the user's profile city.")] = None,
        cuisine: Annotated[str | None, Field(description="Cuisine, e.g. 'North Indian', 'Biryani'.")] = None,
        query: Annotated[str | None, Field(description="Free text: restaurant, cuisine or dish name, e.g. 'paneer'.")] = None,
        diet: Annotated[str | None, Field(description="veg | jain | eggetarian | nonveg. Can only tighten the profile diet.")] = None,
        veg: Annotated[bool | None, Field(description="Shortcut: true = vegetarian only.")] = None,
        exclude_allergens: Annotated[list[str] | None, Field(description="Extra allergens to avoid, e.g. ['soy'].")] = None,
        max_price: Annotated[float | None, Field(gt=0, description="Max price in rupees of an eligible dish.")] = None,
        max_eta_minutes: Annotated[int | None, Field(gt=0, description="Maximum delivery ETA in minutes.")] = None,
        min_rating: Annotated[float | None, Field(ge=0, le=5)] = None,
        limit: Annotated[int, Field(ge=1, le=25)] = 10,
        location: Annotated[str | None, Field(description="Alias of city.")] = None,
        budget: Annotated[float | None, Field(gt=0, description="Alias of max_price.")] = None,
        max_eta: Annotated[int | None, Field(gt=0, description="Alias of max_eta_minutes.")] = None,
    ) -> RestaurantSearchResult:
        def go(db, uid):
            raw_diet = diet or ("veg" if veg else None)
            try:
                d = _diet.validate_python(raw_diet).value if raw_diet else None
            except ValidationError:
                raise AppError("diet must be one of veg, jain, eggetarian, nonveg", code="validation_error", status_code=422)
            price = max_price if max_price is not None else budget
            return catalog_service.search_restaurants(
                db, uid, city=city or location, cuisine=cuisine, query=query, diet=d,
                exclude_allergens=exclude_allergens,
                max_price=Decimal(str(price)) if price is not None else None,
                max_eta=max_eta_minutes if max_eta_minutes is not None else max_eta,
                min_rating=min_rating, limit=limit)
        return await run_tool(go)