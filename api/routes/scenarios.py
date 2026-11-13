"""Whole scenario payloads: the same content as data/scenarios/*.json, built live."""
from fastapi import APIRouter, Depends, HTTPException

from api.context import Context, get_context
from api.schemas import PlannerGrid, ScenarioList, ScenarioPayload

router = APIRouter(tags=["scenarios"])


@router.get("/scenarios", response_model=ScenarioList)
def list_scenarios(ctx: Context = Depends(get_context)) -> dict:
    return {"scenarios": [{"id": sid, "title": s["title"], "description": s["description"]}
                          for sid, s in ctx.scenarios.items()]}


@router.get("/scenarios/{scenario_id}", response_model=ScenarioPayload)
def get_scenario(scenario_id: str, ctx: Context = Depends(get_context)) -> dict:
    try:
        return ctx.scenario(scenario_id)
    except KeyError:
        raise HTTPException(404, f"unknown scenario {scenario_id!r}; see GET /scenarios") from None


@router.get("/planner/grid", response_model=PlannerGrid)
def planner_grid(ctx: Context = Depends(get_context)) -> dict:
    return ctx.planner_grid()
