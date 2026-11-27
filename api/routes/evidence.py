"""Evidence screen: the committed final evaluation report, tagged. Read-only; nothing is simulated on request."""
from fastapi import APIRouter, Depends

from api.context import Context, get_context
from api.schemas import EvidencePayload
from ushma import config, evidence

router = APIRouter(tags=["evidence"])


@router.get("/evidence", response_model=EvidencePayload)
def get_evidence(ctx: Context = Depends(get_context)) -> dict:
    return evidence.evidence_payload(config.load_evaluation_report(), ctx.tariff)
