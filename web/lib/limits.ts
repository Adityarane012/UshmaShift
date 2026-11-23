// Request limits the UI offers. They mirror config/scenarios.yaml → request_limits and planner_grid, and
// tests/unit/diff_limits_sync.test.ts fails if the two ever differ. The API enforces them again (422).
export const DELAY_LIMITS = { min: 15, max: 360, step: 15 } as const;

export const DELAY_OPTIONS_MIN: readonly number[] = Array.from(
  { length: (DELAY_LIMITS.max - DELAY_LIMITS.min) / DELAY_LIMITS.step + 1 },
  (_, i) => DELAY_LIMITS.min + i * DELAY_LIMITS.step,
);

/** Planner sliders step by the precomputed grid's own steps (planner_grid), live and offline. */
export const COAL_LIMITS = { min: 7, max: 12, step: 0.5 } as const;
export const PAYBACK_LIMITS = { min: 2, max: 6, step: 1 } as const;
/** Vendor quote in rupees (request_limits.quote_rs); the field takes lakh, see lib/quote.ts. */
export const QUOTE_LIMITS = { min: 1, max: 1_000_000_000 } as const;
