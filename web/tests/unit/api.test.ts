import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { API_URL, ApiError, loadScenario, replan } from "@/lib/api";

const file = JSON.parse(readFileSync(path.resolve(__dirname, "..", "..", "..", "data", "scenarios", "reference_day.json"), "utf8"));
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** A fetch stand-in: routes by URL, records calls. */
function fakeFetch(routes: Record<string, (init?: RequestInit) => Promise<Response>>) {
  const calls: string[] = [];
  const f = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push(url);
    const hit = Object.keys(routes).find((k) => url.endsWith(k));
    if (!hit) throw new TypeError(`no route for ${url}`);
    return routes[hit]!(init);
  }) as typeof fetch;
  return { f, calls };
}

const hang = (init?: RequestInit) => new Promise<Response>((_, reject) => {
  init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
});

describe("loadScenario", () => {
  it("uses the engine when /status answers", async () => {
    const { f } = fakeFetch({ "/status": async () => json({ status: "ok", schema_version: 1 }),
      "/scenarios/reference_day": async () => json(file) });
    const r = await loadScenario("reference_day", f);
    expect(r.source).toBe("api");
    expect(r.data.dispatch.plan.status).toBe("optimal");
  });

  it("falls back to the file when /status times out", async () => {
    const { f, calls } = fakeFetch({ "/status": hang, "/scenarios/reference_day.json": async () => json(file) });
    const r = await loadScenario("reference_day", f);
    expect(r.source).toBe("offline");
    expect(calls.at(-1)).toBe("/scenarios/reference_day.json");
  }, 5000);

  it("falls back to the file when the engine fails with a 500", async () => {
    const { f } = fakeFetch({ "/status": async () => json({ status: "ok", schema_version: 1 }),
      "/scenarios/reference_day": async () => json({ detail: "boom" }, 500),
      "/scenarios/reference_day.json": async () => json(file) });
    expect((await loadScenario("reference_day", f)).source).toBe("offline");
  });

  it("does not hide a wrong scenario id behind the offline file", async () => {
    const { f } = fakeFetch({ "/status": async () => json({ status: "ok", schema_version: 1 }),
      "/scenarios/nope": async () => json({ detail: "unknown scenario 'nope'" }, 404) });
    await expect(loadScenario("nope", f)).rejects.toMatchObject({ status: 404 });
  });

  it("refuses a payload with an untagged number", async () => {
    const { f } = fakeFetch({ "/status": hang, "/scenarios/bad.json": async () => json({ cost: 40334 }) });
    await expect(loadScenario("bad", f)).rejects.toThrow(/Untagged/);
  }, 5000);
});

describe("replan", () => {
  it("passes the engine's 422 reason through", async () => {
    const { f, calls } = fakeFetch({ "/dispatch/replan": async () => json({ detail: "batches 'B06' and 'B01' overlap on machine 'H2'" }, 422) });
    await expect(replan("reference_day", [{ batch_id: "B01", delay_min: 240 }], f))
      .rejects.toMatchObject({ status: 422, message: expect.stringContaining("overlap on machine 'H2'") });
    expect(calls).toEqual([`${API_URL}/dispatch/replan`]);
  });

  it("reports an unreachable engine as status 0", async () => {
    const f = (async () => { throw new TypeError("Failed to fetch"); }) as typeof fetch;
    const err = await replan("reference_day", [{ batch_id: "B01", delay_min: 60 }], f).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
  });
});
