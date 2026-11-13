"""Request limits from config/scenarios.yaml (request_limits). Breaking one is a 422 with the reason."""
from __future__ import annotations

from typing import Any, Mapping

from fastapi import HTTPException


def check(name: str, value: float, limits: Mapping[str, Any]) -> None:
    """422 if `value` is outside [min, max], or off the step grid when the limit has a step."""
    spec = limits[name]
    if not spec["min"] <= value <= spec["max"]:
        raise HTTPException(422, f"{name} must be between {spec['min']} and {spec['max']}, got {value}")
    step = spec.get("step")
    if step:
        steps = (value - spec["min"]) / step
        if abs(steps - round(steps)) > 1e-9:
            raise HTTPException(422, f"{name} must be a multiple of {step} from {spec['min']}, got {value}")
