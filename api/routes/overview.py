"""Owner Overview screen."""
from fastapi import APIRouter, Depends, HTTPException

from api.context import REFERENCE_SCENARIO, Context, get_context
from api.schemas import OverviewResponse

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=OverviewResponse)
def overview(scenario: str = REFERENCE_SCENARIO, ctx: Context = Depends(get_context)) -> dict:
    try:
        return {"scenario_id": scenario, "overview": ctx.scenario(scenario)["overview"]}
    except KeyError:
        raise HTTPException(404, f"unknown scenario {scenario!r}") from None
