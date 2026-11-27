// Data access with offline fallback (web/CLAUDE.md). Live engine first; if it is unreachable or fails,
// the generated scenario files in /scenarios/*.json. Every payload passes assertTagged before use.
import { assertTagged } from "./guard";
import type { EvidencePayload, HealthPayload, PlanRequest, PlanResponse, PlannerGrid, ReplanDelay, ReplanResponse, ScenarioPayload } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const STATUS_TIMEOUT_MS = 1500;
export const REQUEST_TIMEOUT_MS = 20000; // the dispatcher's own solver limit

export type Source = "api" | "offline";

export interface Loaded<T> {
  data: T;
  source: Source;
}

type Fetch = typeof fetch;

async function fetchJson(f: Fetch, url: string, init: RequestInit = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await f(url, { ...init, signal: ctrl.signal });
    if (!r.ok) {
      const detail = await r.json().then((b) => b?.detail, () => undefined);
      throw new ApiError(r.status, typeof detail === "string" ? detail : `HTTP ${r.status}`);
    }
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** True if the engine answers /status within STATUS_TIMEOUT_MS. */
export async function apiReachable(f: Fetch = fetch): Promise<boolean> {
  try {
    const s = await fetchJson(f, `${API_URL}/status`, {}, STATUS_TIMEOUT_MS);
    return s?.status === "ok";
  } catch {
    return false;
  }
}

/** A named scenario: from the engine if it answers, else from /scenarios/<id>.json. */
export async function loadScenario(id: string, f: Fetch = fetch): Promise<Loaded<ScenarioPayload>> {
  if (await apiReachable(f)) {
    try {
      return { data: assertTagged(await fetchJson(f, `${API_URL}/scenarios/${encodeURIComponent(id)}`)), source: "api" };
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) throw e; // a wrong id is not an outage
      /* engine died between /status and now: fall through to the file */
    }
  }
  return { data: assertTagged(await fetchJson(f, `/scenarios/${encodeURIComponent(id)}.json`)), source: "offline" };
}

/** A scenario straight from its generated file, without trying the engine (offline mode). */
export async function loadScenarioFile(id: string, f: Fetch = fetch): Promise<ScenarioPayload> {
  return assertTagged(await fetchJson(f, `/scenarios/${encodeURIComponent(id)}.json`));
}

/** Re-plan after delays. Throws ApiError(422) with the engine's reason for a bad request,
 *  and ApiError(0) when the engine cannot be reached, so the caller can switch to offline. */
export async function replan(scenario: string, delays: ReplanDelay[], f: Fetch = fetch): Promise<ReplanResponse> {
  try {
    return assertTagged(await fetchJson(f, `${API_URL}/dispatch/replan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario, delays }),
    }));
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new ApiError(0, "The engine is not reachable.");
  }
}

/** The planner grid: from the engine if it answers, else from /scenarios/planner_grid.json. */
export async function loadPlannerGrid(f: Fetch = fetch): Promise<Loaded<PlannerGrid>> {
  if (await apiReachable(f)) {
    try {
      return { data: assertTagged(await fetchJson(f, `${API_URL}/planner/grid`)), source: "api" };
    } catch {
      /* engine died between /status and now: fall through to the file */
    }
  }
  return { data: assertTagged(await fetchJson(f, "/scenarios/planner_grid.json")), source: "offline" };
}

/** The Planner's answer for the values on the sliders. Throws ApiError(422) with the engine's reason for a bad
 *  request, and ApiError(0) when the engine cannot be reached, so the caller can switch to offline. */
export async function plan(body: PlanRequest, f: Fetch = fetch): Promise<PlanResponse> {
  try {
    return assertTagged(await fetchJson(f, `${API_URL}/plan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }));
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new ApiError(0, "The engine is not reachable.");
  }
}

/** The evaluation evidence: from the engine if it answers, else from /scenarios/evidence.json. */
export async function loadEvidence(f: Fetch = fetch): Promise<Loaded<EvidencePayload>> {
  if (await apiReachable(f)) {
    try {
      return { data: assertTagged(await fetchJson(f, `${API_URL}/evidence`)), source: "api" };
    } catch {
      /* engine died between /status and now: fall through to the file */
    }
  }
  return { data: assertTagged(await fetchJson(f, "/scenarios/evidence.json")), source: "offline" };
}

/** The boiler-health month: from the engine if it answers, else from /scenarios/health.json. */
export async function loadHealth(f: Fetch = fetch): Promise<Loaded<HealthPayload>> {
  if (await apiReachable(f)) {
    try {
      return { data: assertTagged(await fetchJson(f, `${API_URL}/health`)), source: "api" };
    } catch {
      /* engine died between /status and now: fall through to the file */
    }
  }
  return { data: assertTagged(await fetchJson(f, "/scenarios/health.json")), source: "offline" };
}
