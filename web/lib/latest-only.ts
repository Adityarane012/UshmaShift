// One request at a time, newest wins. While a request is in flight, further changes only remember the latest
// arguments; when it finishes, a result that is no longer the newest is dropped and the newest is sent.
// So at most one request is ever in flight, and the screen always ends on the last value.
export interface LatestOnly<A> {
  schedule(arg: A): void;
  /** True while a request is running or waiting. */
  busy(): boolean;
}

export function latestOnly<A, R>(
  run: (arg: A) => Promise<R>,
  onResult: (result: R, arg: A) => void,
  onError: (error: unknown, arg: A) => void,
): LatestOnly<A> {
  let pending: { arg: A } | null = null;
  let running = false;

  async function drain() {
    running = true;
    while (pending) {
      const { arg } = pending;
      pending = null;
      try {
        const result = await run(arg);
        if (!pending) onResult(result, arg); // otherwise stale: a newer request follows
      } catch (error) {
        if (!pending) onError(error, arg);
      }
    }
    running = false;
  }

  return {
    schedule(arg) {
      pending = { arg };
      if (!running) void drain();
    },
    busy: () => running || pending !== null,
  };
}
