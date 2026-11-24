"use client";
// The 24-hour tariff band above every time chart (UI_SPEC §3.2). Positions follow the windows' own
// start/end minutes; prices are the engine's Valued numbers, tagged with the dot form of the chip (UI_SPEC §3.1: dense).
import { Valued } from "@/components/ui/Valued";
import type { TariffSection } from "@/lib/types";
import { MINUTES_PER_DAY, PLOT_LEFT, PLOT_RIGHT } from "./layout";

const FILL: Record<string, string> = {
  solar: "bg-[color-mix(in_srgb,var(--solar)_35%,transparent)] border-t-2 border-solar",
  peak: "bg-peak-ribbon border-t-2 border-peak",
};

export function TariffRibbon({ tariff, showPrices = true }: { tariff: TariffSection; showPrices?: boolean }) {
  return (
    <div className="relative" style={{ marginLeft: PLOT_LEFT, marginRight: PLOT_RIGHT }} aria-label="Tariff windows over the day">
      <div className="relative flex h-[18px] w-full overflow-hidden rounded-sm">
        {tariff.windows.map((w) => (
          <div
            key={`${w.name}-${w.start_min}`}
            data-window={w.name}
            className={`flex h-full items-center justify-center overflow-hidden border-r border-panel text-[10px] ${FILL[w.name] ?? "bg-line border-t-2 border-line"}`}
            style={{ width: `${((w.end_min - w.start_min) / MINUTES_PER_DAY) * 100}%` }}
            title={`${w.name} window`}
          >
            <span className="flex items-center gap-1 whitespace-nowrap px-1 font-mono text-text">
              <span className="uppercase">{w.name}</span>
              {showPrices ? <Valued v={w.price_rs_per_kwh} dot onColour className="[&_span]:text-[10px]" /> : null}
            </span>
          </div>
        ))}
      </div>
      {!tariff.verified && (
        <span className="absolute -top-[2px] right-0 translate-y-[-100%] font-mono text-[9px] uppercase text-solar">
          tariff unverified
        </span>
      )}
    </div>
  );
}
