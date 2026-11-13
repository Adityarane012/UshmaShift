"use client";
import { MotionConfig } from "motion/react";
import type { ReactNode } from "react";

/** Honour the reader's reduced-motion setting for everything on the landing route. */
export function LandingMotion({ children }: { children: ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}
