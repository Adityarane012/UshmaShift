// Recipe & Pinch edge cases (PLAN row 6b): one batch, twenty batches, a midnight wrap, an empty plan and curves with no
// overlap region. Payload shapes come from the committed reference day, cut or copied.
import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BatchGantt, dayPieces } from "@/components/recipes/BatchGantt";
import { CompositeChart } from "@/components/recipes/CompositeChart";
import type { BatchOut, ScenarioPayload } from "@/lib/types";

const ref = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "reference_day.json"), "utf8")) as ScenarioPayload;

afterEach(() => { cleanup(); vi.resetModules(); vi.doUnmock("@/lib/api"); vi.doUnmock("@/lib/source-context"); });

const gantt = (batches: BatchOut[]) => render(
  <BatchGantt batches={batches} effluent={ref.effluent.filter((e) => batches.some((b) => b.id === e.batch_id))} tariff={ref.tariff} />);

describe("batch Gantt", () => {
  it("splits a span that runs past midnight and leaves others whole", () => {
    expect(dayPieces(60, 180)).toEqual([[60, 120]]);
    expect(dayPieces(1380, 1500)).toEqual([[1380, 60], [0, 60]]);
    expect(dayPieces(1440, 1500)).toEqual([[0, 60]]);
  });

  it("draws one batch as one segment per step on its machine", () => {
    const one = ref.batches[0]!;
    const { container } = gantt([one]);
    expect(container.querySelectorAll("[data-machine]")).toHaveLength(1);
    expect(container.querySelectorAll(`[data-segment="${one.id}"]`)).toHaveLength(one.steps.length);
  });

  it("draws twenty batches", () => {
    const twenty = Array.from({ length: 20 }, (_, i) => ({ ...ref.batches[i % ref.batches.length]!, id: `X${i}` }));
    const { container } = gantt(twenty);
    for (const b of twenty) expect(container.querySelectorAll(`[data-segment="${b.id}"]`).length).toBeGreaterThan(0);
  });

  it("wraps a step past midnight into two pieces and says so", () => {
    const step = { ...ref.batches[0]!.steps[0]!, heat_start_min: 1420, drain_min: { ...ref.batches[0]!.steps[0]!.drain_min, value: 1480 } };
    const late = { ...ref.batches[0]!, id: "LATE", wraps_midnight: true, steps: [step] };
    const { container } = gantt([late]);
    expect(container.querySelectorAll('[data-segment="LATE"]')).toHaveLength(2);
    expect(container.textContent).toContain("continues at the start of the day");
  });
});

describe("composite curves", () => {
  it("says nothing can be recovered when the curves do not overlap", () => {
    const apart = { ...ref.pinch, overlap_start_gj: null, overlap_end_gj: null, closest: null };
    render(<CompositeChart pinch={apart} />);
    expect(screen.getByTestId("no-overlap").textContent).toContain("nothing can be recovered");
  });

  it("says there are no streams when both curves are empty", () => {
    render(<CompositeChart pinch={{ ...ref.pinch, hot_curve: [], cold_curve: [] }} />);
    expect(screen.getByTestId("no-curves")).toBeTruthy();
  });
});

describe("empty plan", () => {
  it("shows that there are no batches instead of empty charts", async () => {
    vi.doMock("@/lib/api", () => ({ loadScenario: async () => ({ data: { ...ref, batches: [], effluent: [] }, source: "offline" }) }));
    vi.doMock("@/lib/source-context", () => ({ useSource: () => ({ setSource: () => {}, setHeader: () => {} }) }));
    const { RecipeScreen } = await import("@/components/recipes/RecipeScreen");
    render(<RecipeScreen />);
    await waitFor(() => expect(screen.getByTestId("no-batches").textContent).toContain("no batches"));
  });
});
