"use client";
// One row per detected event, in time order. No rupees or coal per event: the spec gives no formula for them.
import { Valued } from "@/components/ui/Valued";
import { clock } from "@/lib/format";
import type { HealthEvent } from "@/lib/types";

const MINUTES_PER_DAY = 1440;
/** "day 3, 07:04": the position of a minute counted from the start of the run. */
export const dayClock = (min: number) => `day ${Math.floor(min / MINUTES_PER_DAY) + 1}, ${clock(min % MINUTES_PER_DAY)}`;

export function EventList({ events }: { events: HealthEvent[] }) {
  if (events.length === 0) return <p className="mt-2 text-[13px]" data-testid="no-events">No waste events in this month.</p>;
  return (
    <div className="mt-2" data-testid="events">
      <ol className="divide-y divide-line">
        {events.map((e) => (
          <li key={`${e.kind}-${e.start_min}`} className="py-2 text-[13px]" data-kind={e.kind}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <span className="font-semibold">{e.label}</span>
              <span className="font-mono text-[12px] text-muted">{dayClock(e.start_min)}</span>
            </div>
            <div className="flex flex-wrap gap-x-4 text-[12px] text-muted">
              <span>lasted <Valued v={e.duration} dot /></span>
              {e.observed && <span>read <Valued v={e.observed} dot /></span>}
              {e.baseline && <span>usual <Valued v={e.baseline} dot /></span>}
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-[12px] text-muted">Rupees and coal lost per event are not shown: the model has no formula for them yet.</p>
    </div>
  );
}
