// Offline Planner: the sliders select a precomputed point. Choosing the nearest point is a lookup, not a
// calculation: every number shown comes from that point's own engine values.
import type { GridPoint, PlannerGrid } from "./types";

/** The grid point closest to (coal, payback); ties go to the cheaper coal. Null for an empty grid. */
export function nearestGridPoint(grid: PlannerGrid, coal: number, payback: number): GridPoint | null {
  let best: GridPoint | null = null;
  let bestDist = Number.POSITIVE_INFINITY;
  for (const p of grid.points) {
    const d = Math.abs(p.coal_rs_per_kg.value - coal) + Math.abs(p.payback_target_years.value - payback);
    if (d < bestDist - 1e-12) {
      best = p;
      bestDist = d;
    }
  }
  return best;
}

/** The grid's points for one payback target, in coal order (the sensitivity chart's x axis). */
export function pointsForPayback(grid: PlannerGrid, payback: number): GridPoint[] {
  return grid.points
    .filter((p) => Math.abs(p.payback_target_years.value - payback) < 1e-9)
    .sort((a, b) => a.coal_rs_per_kg.value - b.coal_rs_per_kg.value);
}
