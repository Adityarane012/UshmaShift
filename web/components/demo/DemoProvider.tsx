"use client";
// Demo mode state (UI_SPEC §5). On only when an address carried ?demo=1; it then stays on while the app is open, so
// moving between screens keeps it. A jump to a step navigates there and leaves one request for that screen to act on
// once, when its data has arrived (useDemoStep). Without the flag nothing listens and nothing renders.
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { loadHealth } from "@/lib/api";
import { DEMO_STEPS, demoFlag, demoKey, withDemo, type DemoStepId } from "@/lib/demo";

interface Request {
  id: DemoStepId;
  seq: number;
}

interface Demo {
  on: boolean;
  /** Step number 1 to 8, or 0 before any. */
  current: number;
  startedAt: number;
  request: Request | null;
  goto: (n: number) => void;
  restartClock: () => void;
  /** True the first time a request is claimed, false afterwards. */
  take: (seq: number) => boolean;
}

const OFF: Demo = { on: false, current: 0, startedAt: 0, request: null, goto: () => {}, restartClock: () => {}, take: () => false };
const Context = createContext<Demo>(OFF);
export const useDemo = () => useContext(Context);

export function DemoProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [on, setOn] = useState(false);
  const [current, setCurrent] = useState(0);
  const [startedAt, setStartedAt] = useState(0);
  const [request, setRequest] = useState<Request | null>(null);
  const seq = useRef(0);
  const taken = useRef(0);

  useEffect(() => {
    const flag = demoFlag(window.location.search);
    if (flag === null) return;
    setOn(flag);
    if (!flag) return;
    setStartedAt((t) => t || Date.now());
    setCurrent((n) => n || (DEMO_STEPS.find((s) => s.path === path)?.n ?? 0));
  }, [path]);

  // The engine takes some seconds to work out the Health month the first time: ask now, so step 6 does not wait.
  // A failure here changes nothing; the Health screen asks again and says what went wrong.
  useEffect(() => {
    if (on) loadHealth().catch(() => undefined);
  }, [on]);

  const goto = useCallback((n: number) => {
    const step = DEMO_STEPS.find((s) => s.n === n);
    if (!step) return;
    seq.current += 1;
    setCurrent(n);
    setRequest({ id: step.id, seq: seq.current });
    router.push(withDemo(step.path), { scroll: false });
  }, [router]);

  useEffect(() => {
    if (!on) return;
    const onKey = (e: KeyboardEvent) => {
      const k = demoKey(e);
      if (!k) return;
      e.preventDefault();
      goto(k.kind === "jump" ? k.n : Math.min(current + 1, DEMO_STEPS.length));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [on, current, goto]);

  const restartClock = useCallback(() => setStartedAt(Date.now()), []);
  const take = useCallback((n: number) => {
    if (taken.current >= n) return false;
    taken.current = n;
    return true;
  }, []);

  const value = useMemo(() => ({ on, current, startedAt, request, goto, restartClock, take }),
    [on, current, startedAt, request, goto, restartClock, take]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

/** Run `act` once when the presenter jumps to step `id` and the screen is `ready` for it. */
export function useDemoStep(id: DemoStepId, ready: boolean, act: () => void) {
  const { on, request, take } = useDemo();
  const latest = useRef(act);
  latest.current = act;
  useEffect(() => {
    if (!on || !ready || request?.id !== id || !take(request.seq)) return;
    latest.current();
  }, [on, ready, id, request, take]);
}

const GAP_PX = 8;

/** The nearest ancestor the reader can scroll. `scrollIntoView` is not used: it also moves containers that hide their
 *  overflow, which here would slide the whole shell, top bar and all, off the screen. */
function scroller(el: Element): Element | null {
  for (let box = el.parentElement; box; box = box.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(box).overflowY) && box.scrollHeight > box.clientHeight) return box;
  }
  return null;
}

/** Bring the part of the screen a step talks about to the top, once it has been laid out. */
export function demoScroll(anchor: string) {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const el = document.querySelector(`[data-demo="${anchor}"]`);
    if (!el) return;
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    const box = scroller(el);
    const from = el.getBoundingClientRect().top - GAP_PX;
    if (box) box.scrollTo({ top: box.scrollTop + from - box.getBoundingClientRect().top, behavior });
    else window.scrollTo({ top: window.scrollY + from, behavior });
  }));
}
