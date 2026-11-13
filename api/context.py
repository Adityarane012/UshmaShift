"""What every route needs: config loaded once, payloads cached per scenario.

`get_context` is a FastAPI dependency, so tests can swap in a different plant
(e.g. a contract demand too small to run) with `app.dependency_overrides`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from ushma import config, payloads
from ushma.types import BatchPlan, Plant, Recipe, Tariff

REFERENCE_SCENARIO = "reference_day"


@dataclass
class Context:
    plant: Plant
    tariff: Tariff
    recipes: dict[str, Recipe]
    recipes_provenance: str
    batch_plan: BatchPlan
    scenario_config: dict[str, Any]
    _cache: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def scenarios(self) -> dict[str, Any]:
        return self.scenario_config["scenarios"]

    @property
    def limits(self) -> dict[str, Any]:
        return self.scenario_config["request_limits"]

    def scenario(self, scenario_id: str) -> dict[str, Any]:
        """The full payload for a named scenario, built once. KeyError if the id is unknown."""
        if scenario_id not in self.scenarios:
            raise KeyError(scenario_id)
        if scenario_id not in self._cache:
            self._cache[scenario_id] = payloads.scenario_payload(
                scenario_id, self.scenarios[scenario_id], self.plant, self.tariff, self.recipes,
                self.recipes_provenance, self.batch_plan)
        return self._cache[scenario_id]

    def planner_grid(self) -> dict[str, Any]:
        if "planner_grid" not in self._cache:
            self._cache["planner_grid"] = payloads.planner_grid_payload(
                self.scenario_config["planner_grid"], self.plant, self.tariff, self.recipes_provenance)
        return self._cache["planner_grid"]


def load_context(plant: Plant | None = None) -> Context:
    """Read config. Pass `plant` to run against a modified plant (tests)."""
    plant = plant or config.load_plant()
    return Context(plant=plant, tariff=config.load_tariff(plant.tariff_id), recipes=config.load_recipes(),
                   recipes_provenance=config.recipes_provenance(),
                   batch_plan=config.load_batch_plan("batch_plan_reference"),
                   scenario_config=config.load_scenario_config())


@lru_cache(maxsize=1)
def _default_context() -> Context:
    return load_context()


def get_context() -> Context:
    return _default_context()
