// Motion tokens (UI_SPEC §2.5). Only transform, opacity and stroke-dashoffset animate; a motion that
// explains no state change is removed. Reduced motion is honoured globally through <MotionConfig reducedMotion="user">.
import type { Transition } from "motion/react";

export const DUR = { quick: 0.15, enter: 0.28, count: 0.6, replan: 0.7 } as const;
export const EASE_ENTER = [0.2, 0.8, 0.2, 1] as const;
export const EASE_REPLAN = [0.4, 0, 0.2, 1] as const;
const STAGGER = 0.04;
const MAX_STAGGERED = 6;

/** Entrance for the i-th item of a group: rise 6 px and fade in, 40 ms apart, at most 6 staggered. */
export function enter(i = 0) {
  return {
    initial: { opacity: 0, y: 6 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: DUR.enter, ease: EASE_ENTER, delay: Math.min(i, MAX_STAGGERED - 1) * STAGGER } satisfies Transition,
  };
}

/** Panels that open from a button (the delay picker): grow from its corner, leave quickly. */
export const pop = {
  initial: { opacity: 0, scale: 0.96, y: -4 },
  animate: { opacity: 1, scale: 1, y: 0, transition: { duration: DUR.enter, ease: EASE_ENTER } },
  exit: { opacity: 0, scale: 0.98, transition: { duration: DUR.quick } },
} as const;

export const fade = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: { duration: DUR.enter, ease: EASE_ENTER } },
  exit: { opacity: 0, transition: { duration: DUR.quick } },
} as const;
