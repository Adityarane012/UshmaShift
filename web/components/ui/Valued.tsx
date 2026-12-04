"use client";
// The ONLY way a number reaches the screen (web/CLAUDE.md, UI_SPEC §3.1): value, unit, provenance chip.
// A missing or unknown provenance renders a red UNTAGGED chip, so the bug is visible, not silent.
import { animate, useMotionValue, useMotionValueEvent, useReducedMotion } from "motion/react";
import { useEffect, useId, useState } from "react";
import { formatNumber, formatValued, PROVENANCE_LABEL, PROVENANCE_MEANING } from "@/lib/format";
import { DUR } from "@/lib/motion";
import type { Provenance, Valued as V } from "@/lib/types";

/** The number on screen eases from its previous value to the new one (UI_SPEC §2.5 "count").
 *  fromZero: also count up once on first mount (client-rendered KPI tiles only, never server-rendered text). */
function useCountTo(target: number, enabled: boolean, fromZero: boolean): number {
  const reduce = useReducedMotion();
  const live = enabled && !reduce && Number.isFinite(target);
  const mv = useMotionValue(live && fromZero ? 0 : target);
  const [shown, setShown] = useState(mv.get());
  useMotionValueEvent(mv, "change", setShown);
  useEffect(() => {
    if (!live) {
      mv.jump(target);
      setShown(target);
      return;
    }
    const controls = animate(mv, target, { duration: DUR.count, ease: "easeOut" });
    return () => controls.stop();
  }, [target, live, mv]);
  return shown;
}

const KNOWN = new Set<string>(Object.keys(PROVENANCE_LABEL));

/** Renders "kW_th" as kW with a subscript th, so thermal and electric power stay distinct on screen. */
export function Unit({ unit }: { unit: string }) {
  const m = unit.match(/^(.*?)_(th|e)(\b.*)$/);
  if (!m) return <>{unit}</>;
  return (
    <>
      {m[1]}
      <sub className="text-[0.75em]">{m[2]}</sub>
      {m[3]}
    </>
  );
}

/** Layout, in screen pixels: the tooltip's width (w-72) and the room it keeps from the window's sides. */
const TIP_PX = 288;
const TIP_MARGIN_PX = 24;

export function ProvenanceChip({ v, dot = false }: { v: Pick<V, "provenance" | "source"> | null | undefined; dot?: boolean }) {
  const [open, setOpen] = useState(false);
  const [shiftPx, setShiftPx] = useState(0);
  const tipId = useId();
  /** Open under the chip, slid sideways as far as it takes to stay inside the window. */
  const show = (chip: HTMLElement) => {
    const left = chip.getBoundingClientRect().left;
    const room = document.documentElement.clientWidth;
    const width = Math.min(TIP_PX, room - 2 * TIP_MARGIN_PX);
    setShiftPx(Math.max(Math.min(0, room - TIP_MARGIN_PX - width - left), TIP_MARGIN_PX - left));
    setOpen(true);
  };
  const p = v?.provenance as Provenance | undefined;
  const known = p !== undefined && KNOWN.has(p);
  const label = known ? PROVENANCE_LABEL[p] : "UNTAGGED";
  const colour = known ? `var(--prov-${p})` : "var(--prov-untagged)";
  const text = known ? (p === "benchmark" ? "var(--muted)" : colour) : colour;
  const meaning = known ? PROVENANCE_MEANING[p] : "No provenance tag: this number should not be shown.";
  return (
    <span className="relative inline-flex">
      <button
        type="button"
        aria-describedby={open ? tipId : undefined}
        aria-label={`${label}${v?.source ? `, source: ${v.source}` : ""}`}
        onMouseEnter={(e) => show(e.currentTarget)}
        onMouseLeave={() => setOpen(false)}
        onFocus={(e) => show(e.currentTarget)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        data-provenance={known ? p : "untagged"}
        className={
          dot
            ? "inline-block h-[10px] w-[10px] rounded-full align-middle"
            : "chip font-mono text-[10px] uppercase leading-none tracking-wide px-[5px] py-[3px] rounded-[var(--radius-chip)] border"
        }
        style={dot ? { background: colour } : { borderColor: colour, color: text, borderStyle: p === "assumption" ? "dashed" : "solid" }}
      >
        {dot ? null : label}
      </button>
      {open && (
        <span
          id={tipId}
          role="tooltip"
          style={{ left: shiftPx }}
          // numbers around it never wrap, and config keys have no spaces: both are undone here
          className="absolute top-full z-50 mt-1 w-72 max-w-[calc(100vw-48px)] whitespace-normal [overflow-wrap:anywhere] rounded-md border border-line bg-panel-sunk p-2 text-left text-xs font-sans normal-case tracking-normal text-text shadow-none"
        >
          <span className="block font-semibold">{meaning}</span>
          {v?.source ? <span className="mt-1 block break-words text-muted">Source: {v.source}</span> : null}
        </span>
      )}
    </span>
  );
}

const SIZE = {
  L: "text-[40px] leading-[44px] font-medium",
  M: "text-[20px] leading-[26px] font-medium",
  S: "text-[13px] leading-[18px]",
} as const;

export function Valued({
  v,
  size = "S",
  dot = false,
  chip = true,
  className = "",
  onColour = false,
  count = false,
  fromZero = false,
}: {
  v: V | null | undefined;
  size?: keyof typeof SIZE;
  dot?: boolean;
  chip?: boolean;
  className?: string;
  /** On a coloured background (ribbon segments): units use the main text colour for 4.5:1 contrast. */
  onColour?: boolean;
  /** Ease between values when the number changes (re-plans, the landing clock). */
  count?: boolean;
  fromZero?: boolean;
}) {
  const f = formatValued(v);
  const shown = useCountTo(v?.value ?? Number.NaN, count, fromZero);
  const moving = count && v != null && shown !== v.value;
  const display = moving ? formatNumber(shown, v.unit).number : f.number;
  return (
    <span className={`inline-flex items-baseline gap-[6px] whitespace-nowrap ${className}`} data-valued="">
      <span className={`font-mono tabular-nums ${SIZE[size]} ${v && v.value < 0 ? "text-peak" : ""}`}
        aria-label={moving ? f.number : undefined}>{display}</span>
      {f.unit ? (
        <span className={`font-mono text-[12px] ${onColour ? "text-text" : "text-muted"}`}>
          <Unit unit={f.unit} />
        </span>
      ) : null}
      {chip ? <ProvenanceChip v={v} dot={dot} /> : null}
    </span>
  );
}
