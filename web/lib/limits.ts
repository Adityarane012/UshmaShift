// Request limits the UI offers. They mirror config/scenarios.yaml → request_limits, and
// tests/unit/limits.test.ts fails if the two ever differ. The API enforces them again (422).
export const DELAY_LIMITS = { min: 15, max: 360, step: 15 } as const;

export const DELAY_OPTIONS_MIN: readonly number[] = Array.from(
  { length: (DELAY_LIMITS.max - DELAY_LIMITS.min) / DELAY_LIMITS.step + 1 },
  (_, i) => DELAY_LIMITS.min + i * DELAY_LIMITS.step,
);
