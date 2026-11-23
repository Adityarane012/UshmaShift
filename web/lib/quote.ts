// The vendor-quote field takes lakh (1 lakh = 100,000 rupees), as UI_SPEC §4.3 shows it. The only arithmetic
// here is that unit conversion for the request; the engine does every payback calculation.
import { QUOTE_LIMITS } from "./limits";

export const RUPEES_PER_LAKH = 100_000;

export type QuoteInput =
  | { kind: "empty" }
  | { kind: "ok"; rupees: number }
  | { kind: "invalid"; reason: "not_a_number" | "not_positive" | "too_large" };

/** Parse what was typed in the quote box. Accepts digits with commas or spaces ("38.3", "1,25"). */
export function parseQuoteLakh(text: string): QuoteInput {
  const cleaned = text.trim().replace(/[,\s]/g, "");
  if (cleaned === "") return { kind: "empty" };
  if (!/^[+-]?(\d+\.?\d*|\.\d+)$/.test(cleaned)) return { kind: "invalid", reason: "not_a_number" };
  const lakh = Number(cleaned);
  if (!Number.isFinite(lakh)) return { kind: "invalid", reason: "not_a_number" };
  const rupees = Math.round(lakh * RUPEES_PER_LAKH);
  if (!(lakh > 0) || rupees < QUOTE_LIMITS.min) return { kind: "invalid", reason: "not_positive" };
  if (rupees > QUOTE_LIMITS.max) return { kind: "invalid", reason: "too_large" };
  return { kind: "ok", rupees };
}
