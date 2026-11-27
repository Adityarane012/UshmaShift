"use client";
// Every plant input with its value, tag and source (UI_SPEC §4.6), filterable by provenance.
import { useState } from "react";
import { Valued } from "@/components/ui/Valued";
import { PROVENANCE_LABEL } from "@/lib/format";
import type { PlantInput, Provenance } from "@/lib/types";

export function AssumptionRegister({ inputs }: { inputs: PlantInput[] }) {
  const [only, setOnly] = useState<Provenance | null>(null);
  const present = (Object.keys(PROVENANCE_LABEL) as Provenance[]).filter((p) => inputs.some((i) => i.value.provenance === p));
  const shown = only ? inputs.filter((i) => i.value.provenance === only) : inputs;
  const chip = (p: Provenance | null, label: string) => (
    <button key={label} type="button" aria-pressed={only === p} onClick={() => setOnly(p)}
      className={`min-h-11 rounded-md border px-3 text-[12px] ${only === p ? "border-text" : "border-line text-muted"}`}>
      {label}
    </button>
  );
  return (
    <div data-testid="register">
      <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label="Show inputs by tag">
        {chip(null, "All")}
        {present.map((p) => chip(p, PROVENANCE_LABEL[p]))}
      </div>
      <div className="mt-2 max-h-80 overflow-auto" tabIndex={0} role="region" aria-label="Plant inputs table">
        <table className="w-full text-[12px]">
          <caption className="sr-only">Plant inputs with value, tag and source</caption>
          <thead>
            <tr className="text-muted">
              <th scope="col" className="py-1 text-left font-normal">Input</th>
              <th scope="col" className="py-1 text-right font-normal">Value</th>
              <th scope="col" className="py-1 pl-4 text-left font-normal">Source</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((i) => (
              <tr key={i.field} className="border-t border-line align-top" data-provenance-row={i.value.provenance}>
                <th scope="row" className="py-1 text-left font-mono font-normal">{i.field}</th>
                <td className="py-1 text-right"><Valued v={i.value} /></td>
                <td className="break-words py-1 pl-4 text-muted">{i.value.source ?? i.key}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
