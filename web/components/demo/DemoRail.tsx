"use client";
// The slim step rail of demo mode (UI_SPEC §5): the eight steps, the current one marked, and a clock against the length
// of the talk. Renders nothing without the flag.
import { useEffect, useState } from "react";
import { useDemo } from "@/components/demo/DemoProvider";
import { DEMO_LIMIT_S, DEMO_STEPS, formatElapsed } from "@/lib/demo";

function Clock({ startedAt }: { startedAt: number }) {
  const [now, setNow] = useState(startedAt);
  useEffect(() => {
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, [startedAt]);
  const seconds = Math.max(0, (now - startedAt) / 1000);
  return (
    <span data-testid="demo-timer" className={`whitespace-nowrap font-mono text-[13px] tabular-nums ${seconds > DEMO_LIMIT_S ? "text-peak" : "text-text"}`}>
      {formatElapsed(seconds)} <span className="text-muted">/ {formatElapsed(DEMO_LIMIT_S)}</span>
    </span>
  );
}

export function DemoRail() {
  const { on, current, startedAt, goto, restartClock } = useDemo();
  if (!on) return null;
  return (
    <nav aria-label="Demo steps" data-testid="demo-rail" className="flex shrink-0 items-center gap-3 border-t border-line bg-panel px-3 py-1">
      <ol className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
        {DEMO_STEPS.map((s) => {
          const active = s.n === current;
          return (
            <li key={s.id} className="shrink-0">
              <button type="button" data-demo-step={s.n} aria-current={active ? "step" : undefined} onClick={() => goto(s.n)}
                className={`flex min-h-11 items-center gap-1 rounded-md border px-2 text-[12px] ${active ? "border-ember text-ember" : "border-transparent text-muted hover:text-text"}`}>
                <span className="font-mono">{s.n}</span>
                <span>{s.label}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <Clock startedAt={startedAt} />
      <button type="button" onClick={restartClock} className="min-h-11 whitespace-nowrap rounded-md border border-line px-2 text-[12px] text-muted">
        Restart clock
      </button>
    </nav>
  );
}
