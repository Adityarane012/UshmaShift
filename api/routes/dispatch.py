"""Dispatcher screen: the plan, both baselines, and re-planning after a delay (demo step 4).

Nothing here is sent to equipment (invariant 9). A re-plan is a proposal to accept or reject.
"""
from fastapi import APIRouter, Depends, HTTPException

from api import limits
from api.context import REFERENCE_SCENARIO, Context, get_context
from api.schemas import DispatchResponse, ReplanRequest, ReplanResponse
from ushma import payloads

router = APIRouter(tags=["dispatch"])


@router.get("/dispatch", response_model=DispatchResponse)
def get_dispatch(scenario: str = REFERENCE_SCENARIO, ctx: Context = Depends(get_context)) -> dict:
    try:
        s = ctx.scenario(scenario)
    except KeyError:
        raise HTTPException(404, f"unknown scenario {scenario!r}") from None
    return {"scenario_id": scenario, "tariff": s["tariff"], "dispatch": s["dispatch"]}


@router.post("/dispatch/replan", response_model=ReplanResponse)
def replan(body: ReplanRequest, ctx: Context = Depends(get_context)) -> dict:
    if body.scenario not in ctx.scenarios:
        raise HTTPException(422, f"unknown scenario {body.scenario!r}")
    ids = [d.batch_id for d in body.delays]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "each batch may appear only once in delays")
    for d in body.delays:
        limits.check("delay_min", d.delay_min, ctx.limits)
    # the request's delays REPLACE the scenario's own (replan_payload); an empty list means no delay at all
    delays = [{"batch_ids": [d.batch_id], "delay_min": d.delay_min} for d in body.delays]
    try:
        return payloads.replan_payload(body.scenario, ctx.scenarios[body.scenario], ctx.plant, ctx.tariff,
                                       ctx.recipes, ctx.recipes_provenance, ctx.batch_plan, delays)
    except ValueError as e:                     # unknown batch, or two batches on one machine
        raise HTTPException(422, str(e)) from None
