"""Liveness. The UI pings this to choose between live data and the offline scenario files."""
from fastapi import APIRouter

from api.schemas import Status
from ushma.payloads import SCHEMA_VERSION

router = APIRouter(tags=["status"])


@router.get("/status", response_model=Status)
def status() -> dict:
    return {"status": "ok", "schema_version": SCHEMA_VERSION}
