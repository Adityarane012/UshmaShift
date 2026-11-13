"""Recipe & Pinch screen: batches, compiled heat and effluent drains."""
from fastapi import APIRouter, Depends, HTTPException

from api.context import REFERENCE_SCENARIO, Context, get_context
from api.schemas import RecipesResponse

router = APIRouter(tags=["recipes"])


@router.get("/recipes", response_model=RecipesResponse)
def compiled_recipes(scenario: str = REFERENCE_SCENARIO, ctx: Context = Depends(get_context)) -> dict:
    try:
        s = ctx.scenario(scenario)
    except KeyError:
        raise HTTPException(404, f"unknown scenario {scenario!r}") from None
    return {"scenario_id": scenario, "batches": s["batches"], "effluent": s["effluent"], "demand": s["demand"]}
