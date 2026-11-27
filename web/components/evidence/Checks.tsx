"use client";
// Detector scores, the measurement-and-verification check and the fouling forecast, from the final evaluation.
import type { ReactNode } from "react";
import { Valued } from "@/components/ui/Valued";
import type { Band, EvidenceDetector, EvidenceFouling, EvidenceMv } from "@/lib/types";

export function DetectorTable({ detectors, falseAlarms }: { detectors: EvidenceDetector[]; falseAlarms: Band | null }) {
  return (
    <div className="mt-2 overflow-x-auto" data-testid="detectors">
      <table className="w-full text-[12px]">
        <caption className="sr-only">Detector precision and recall over all runs</caption>
        <thead>
          <tr className="text-muted">
            <th scope="col" className="py-1 text-left font-normal">Fault</th>
            <th scope="col" className="py-1 text-right font-normal">Alerts that were right</th>
            <th scope="col" className="py-1 text-right font-normal">Faults caught</th>
            <th scope="col" className="py-1 text-right font-normal">Caught / injected</th>
          </tr>
        </thead>
        <tbody>
          {detectors.map((d) => (
            <tr key={d.id} className={`border-t border-line ${d.secondary ? "text-muted" : ""}`} data-row={d.id}>
              <th scope="row" className="py-1 text-left font-normal">
                {d.label}
                {d.secondary && <span className="ml-1 rounded-sm border border-line px-1 text-[10px] uppercase">secondary</span>}
              </th>
              <td className="py-1 text-right">{d.precision ? <Valued v={d.precision} dot /> : <span className="text-muted">not scored</span>}</td>
              <td className="py-1 text-right"><Valued v={d.recall} dot /></td>
              <td className="py-1 text-right"><Valued v={d.hits} dot chip={false} /> / <Valued v={d.logged} dot /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {falseAlarms && (
        <p className="mt-2 text-[12px] text-muted">
          False alarms, typical run: <Valued v={falseAlarms.median} dot />.
        </p>
      )}
    </div>
  );
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 border-t border-line py-1">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}

export function FoulingAndMv({ mv, fouling }: { mv: EvidenceMv; fouling: EvidenceFouling }) {
  return (
    <dl className="mt-2 text-[12px]" data-testid="mv-fouling">
      <Line label="Baseline error on held-out days"><Valued v={mv.cv_rmse_pct.median} dot /></Line>
      <Line label="Limit for claiming a saving"><Valued v={mv.cv_limit_pct} dot /></Line>
      <Line label="Estimated fuel saved"><Valued v={mv.estimated_fuel_saved_gj.median} dot /></Line>
      <Line label="True fuel saved in the simulation"><Valued v={mv.true_fuel_saved_gj.median} dot /></Line>
      <Line label="Days summed"><Valued v={mv.reporting_days} dot /></Line>
      <Line label="Runs whose interval held the truth">
        <Valued v={mv.interval_holds_truth} dot /> of <Valued v={mv.runs_with_interval} dot />
      </Line>
      <Line label="Runs warned the interval may be narrow"><Valued v={mv.autocorrelation_warnings} dot /></Line>
      <Line label="Boiler fouling flagged before cleaning">
        <Valued v={fouling.flagged} dot /> of <Valued v={fouling.logged} dot />
      </Line>
      <Line label="Warning before the cleaning, typical"><Valued v={fouling.lead_days.median} dot /></Line>
      <Line label="Predicted payback day against cleaning day"><Valued v={fouling.cleaning_day_error_days.median} dot /></Line>
    </dl>
  );
}
