"use client";
// One square per day of the first run, coloured by the saving against run on demand; a losing day is outlined.
// Colour is never the only signal: the picked day is read out below, and the table view holds every day.
import { useState } from "react";
import { Valued } from "@/components/ui/Valued";
import { formatValued } from "@/lib/format";
import type { EvidenceDay, EvidenceDayStrip } from "@/lib/types";

export function DayStrip({ strip }: { strip: EvidenceDayStrip }) {
  const [picked, setPicked] = useState(0);
  const [table, setTable] = useState(false);
  const top = Math.max(...strip.days.map((d) => d.saved.value), 0);
  const day = strip.days[picked];
  const words = (d: EvidenceDay) => `Day ${d.seq}: ${formatValued(d.saved).number} ${d.saved.value < 0 ? "lost" : "saved"}`;
  return (
    <div className="mt-4" data-testid="day-strip">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[13px] font-semibold">{strip.title}</h3>
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table}
          className="min-h-11 rounded-md border border-line px-3 text-[12px]">
          {table ? "View as squares" : "View as table"}
        </button>
      </div>
      {table ? (
        <div className="mt-2 max-h-64 overflow-auto">
          <table className="text-[12px]">
            <caption className="sr-only">{strip.title}</caption>
            <thead>
              <tr className="text-muted">
                <th scope="col" className="pr-6 text-left font-normal">Day</th>
                <th scope="col" className="text-right font-normal">Saved</th>
              </tr>
            </thead>
            <tbody>
              {strip.days.map((d) => (
                <tr key={d.seq} className="border-t border-line">
                  <th scope="row" className="pr-6 text-left font-normal">{d.seq}</th>
                  <td className="text-right"><Valued v={d.saved} dot /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <div className="mt-2 flex flex-wrap gap-1" role="group" aria-label={`${strip.title}. Pick a day to read it.`}>
            {strip.days.map((d, i) => (
              <button key={d.seq} type="button" aria-label={words(d)} aria-pressed={i === picked} onClick={() => setPicked(i)}
                className={`relative h-7 w-7 overflow-hidden rounded-sm border ${d.saved.value < 0 ? "border-2 border-peak" : i === picked ? "border-text" : "border-line"}`}>
                <span aria-hidden className="absolute inset-0 bg-recovered"
                  style={{ opacity: top > 0 ? 0.2 + 0.8 * Math.max(0, d.saved.value / top) : 0.2 }} />
              </button>
            ))}
          </div>
          {day && (
            <p className="mt-2 text-[13px]" data-testid="picked-day" aria-live="polite">
              Day {day.seq}: <Valued v={day.saved} dot /> {day.saved.value < 0 ? "lost" : "saved"} against run on demand.
            </p>
          )}
        </>
      )}
    </div>
  );
}
