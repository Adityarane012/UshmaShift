// Turns the engine's list of changed slots into contiguous runs for highlighting (UI_SPEC §3.8).
// Grouping only: the engine decides which slots changed.
export interface SlotRun {
  first: number; // first changed slot
  last: number;  // last changed slot, inclusive
}

export function changedRuns(slots: readonly number[]): SlotRun[] {
  const sorted = [...new Set(slots)].sort((a, b) => a - b);
  const runs: SlotRun[] = [];
  for (const s of sorted) {
    const prev = runs[runs.length - 1];
    if (prev && s === prev.last + 1) prev.last = s;
    else runs.push({ first: s, last: s });
  }
  return runs;
}

export function isChanged(slot: number, runs: readonly SlotRun[]): boolean {
  return runs.some((r) => slot >= r.first && slot <= r.last);
}
