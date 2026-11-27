"""Health screen: the frozen detectors on the simulator's development month. Read-only."""
from functools import lru_cache

from fastapi import APIRouter, Depends

from api.context import Context, get_context
from api.schemas import HealthPayload
from ushma import config, health_screen

router = APIRouter(tags=["health"])


@lru_cache(maxsize=1)
def _payload(plant_id: str) -> dict:
    plant = config.load_plant()
    return health_screen.health_payload(plant, config.load_batch_plan("batch_plan_reference"), config.load_dev_seed(),
                                        config.load_detector_config(), config.load_health_settings())


@router.get("/health", response_model=HealthPayload)
def get_health(ctx: Context = Depends(get_context)) -> dict:
    return _payload(ctx.plant.id)
