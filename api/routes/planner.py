"""Fuel-Switch Planner screen: breakeven capex always, simple payback once a quote is entered (D20)."""
from fastapi import APIRouter, Depends, HTTPException

from api import limits
from api.context import Context, get_context
from api.schemas import PlanRequest, PlanResponse
from ushma import payloads

router = APIRouter(tags=["planner"])


@router.post("/plan", response_model=PlanResponse)
def plan(body: PlanRequest, ctx: Context = Depends(get_context)) -> dict:
    limits.check("coal_rs_per_kg", body.coal_rs_per_kg, ctx.limits)
    limits.check("payback_target_years", body.payback_target_years, ctx.limits)
    if body.quote_rs is not None:
        limits.check("quote_rs", body.quote_rs, ctx.limits)
    if body.month is not None and not 1 <= body.month <= 12:
        raise HTTPException(422, f"month must be 1-12, got {body.month}")
    try:
        return payloads.plan_request_payload(
            ctx.plant, ctx.tariff, ctx.recipes_provenance, coal_rs_per_kg=body.coal_rs_per_kg,
            payback_target_years=body.payback_target_years, run_window=body.run_window,
            quote_rs=body.quote_rs, month=body.month)
    except ValueError as e:                     # unknown run window
        raise HTTPException(422, str(e)) from None
