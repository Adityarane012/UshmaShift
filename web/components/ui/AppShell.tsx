"use client";
// App shell (UI_SPEC §2.1): 64 px rail, 56 px top bar with plant, tariff and the live/offline pill.
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { DemoProvider } from "@/components/demo/DemoProvider";
import { DemoRail } from "@/components/demo/DemoRail";
import { fade } from "@/lib/motion";
import { SourceProvider, useSource } from "@/lib/source-context";

const NAV = [
  { href: "/", label: "Home", glyph: "◐" },
  { href: "/overview", label: "Overview", glyph: "◉" },
  { href: "/dispatch", label: "Dispatcher", glyph: "▤" },
  { href: "/planner", label: "Planner", glyph: "▦" },
  { href: "/recipes", label: "Recipes", glyph: "≋" },
  { href: "/health", label: "Health", glyph: "♨" },
  { href: "/evidence", label: "Evidence", glyph: "✓" },
];

function TopBar() {
  const { source, header } = useSource();
  return (
    <header className="flex h-[var(--topbar-h)] items-center gap-4 border-b border-line bg-panel px-4">
      <div className="min-w-0">
        <div className="truncate font-display text-[15px] font-semibold text-text">{header?.plantName ?? "UshmaShift"}</div>
        {header && <div className="truncate text-[12px] text-muted">{header.cluster} · {header.scenarioTitle}</div>}
      </div>
      <div className="ml-auto flex items-center gap-3 text-[12px]">
        {header && (
          <span className="font-mono text-muted">
            tariff {header.tariffId}
            {!header.tariffVerified && <span className="ml-1 rounded-sm border border-solar px-1 text-[10px] uppercase text-solar">unverified</span>}
          </span>
        )}
        {/* the pill changes when the data source changes: that change is worth seeing */}
        <AnimatePresence mode="wait" initial={false}>
          {source === "offline" && (
            <motion.span key="offline" {...fade} role="status" data-testid="offline-pill"
              className="rounded-full border border-solar px-2 py-[2px] font-mono text-[11px] uppercase text-solar">
              ● offline scenario
            </motion.span>
          )}
          {source === "api" && (
            <motion.span key="api" {...fade} data-testid="live-pill"
              className="rounded-full border border-line px-2 py-[2px] font-mono text-[11px] uppercase text-muted">
              ● live engine
            </motion.span>
          )}
        </AnimatePresence>
      </div>
    </header>
  );
}

function Rail() {
  const path = usePathname();
  return (
    <nav aria-label="Screens" className="flex w-[var(--rail-w)] shrink-0 flex-col items-center gap-2 border-r border-line bg-panel py-3">
      {NAV.map((n) => {
        const active = path === n.href;
        return (
          <Link
            key={n.href}
            href={n.href}
            aria-current={active ? "page" : undefined}
            title={n.label}
            className={`relative flex h-11 w-11 flex-col items-center justify-center rounded-md text-[16px] ${active ? "text-ember" : "text-muted hover:text-text"}`}
          >
            {active && <motion.span layoutId="rail-active" className="absolute inset-0 -z-0 rounded-md bg-panel-sunk" />}
            <span aria-hidden className="relative">{n.glyph}</span>
            <span className="relative text-[9px] leading-none">{n.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <SourceProvider>
        <DemoProvider>
          <div className="flex min-h-screen bg-bg text-text xl:h-screen xl:overflow-hidden">
            <Rail />
            <div className="flex min-w-0 flex-1 flex-col">
              <TopBar />
              <main className="min-h-0 min-w-0 flex-1 xl:overflow-hidden">{children}</main>
              <DemoRail />
            </div>
          </div>
        </DemoProvider>
      </SourceProvider>
    </MotionConfig>
  );
}
