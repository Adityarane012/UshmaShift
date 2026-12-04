"use client";
// One baseline comparison: a row per quantity, typical value with its low and high ends, and the range drawn.
import { Valued } from "@/components/ui/Valued";
import type { EvidenceComparison, EvidenceRow } from "@/lib/types";

/** The spread drawn on a track from zero to the high end: a bar from low to high and a mark at the typical value.
 *  Positions only; the numbers beside it are the figures. */
function RangeBar({ row }: { row: EvidenceRow }) {
  const top = Math.max(Math.abs(row.p90.value), Math.abs(row.median.value));
  if (!(top > 0)) return <div className="h-[6px] w-full rounded-full bg-panel-sunk" aria-hidden />;
  const pct = (x: number) => `${(Math.max(0, x) / top) * 100}%`;
  return (
    <div className="relative h-[6px] w-full rounded-full bg-panel-sunk" aria-hidden>
      <div className="absolute inset-y-0 rounded-full bg-recovered opacity-50"
        style={{ left: pct(row.p10.value), width: pct(row.p90.value - row.p10.value), minWidth: 2 }} />
      <div className="absolute -inset-y-[2px] w-[2px] bg-text" style={{ left: `calc(${pct(row.median.value)} - 1px)` }} />
    </div>
  );
}

export function ComparisonTable({ comparison }: { comparison: EvidenceComparison }) {
  return (
    <div className="overflow-x-auto" data-testid={`compare-${comparison.id}`}>
      <table className="w-full text-[12px]">
        <caption className="mb-1 text-left text-[13px] font-semibold">{comparison.label}</caption>
        <thead>
          <tr className="text-muted">
            <th scope="col" className="py-1 text-left font-normal">Per day</th>
            <th scope="col" className="py-1 text-right font-normal">Typical</th>
            <th scope="col" className="py-1 text-right font-normal">Low</th>
            <th scope="col" className="py-1 text-right font-normal">High</th>
          </tr>
        </thead>
        <tbody>
          {comparison.rows.map((r) => (
            <tr key={r.id} className="border-t border-line align-top" data-row={r.id}>
              <th scope="row" className="py-1 pr-2 text-left font-normal">
                {r.label}
                <RangeBar row={r} />
              </th>
              <td className="py-1 pl-3 text-right"><Valued v={r.median} dot /></td>
              <td className="py-1 pl-3 text-right"><Valued v={r.p10} dot /></td>
              <td className="py-1 pl-3 text-right"><Valued v={r.p90} dot /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
