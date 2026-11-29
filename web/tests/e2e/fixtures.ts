import { test as base, expect, type Page } from "@playwright/test";

export const API = "http://localhost:8000";

/** Refuse every request to the engine, as if uvicorn were stopped. */
export async function killApi(page: Page) {
  const port = new URL(API).port;
  await page.route((url) => url.port === port, (route) => route.abort("connectionrefused"));
}

export const test = base.extend<{ apiDown: boolean }>({
  // not "offline": Playwright already has an `offline` option that takes the whole browser offline
  apiDown: async ({}, use, info) => use(info.project.name === "offline"),
  page: async ({ page, apiDown }, use) => {
    if (apiDown) await killApi(page);
    await use(page);
  },
});

export { expect };

/** Open the Dispatcher and wait until the plan is drawn. */
export async function openDispatcher(page: Page, scenario = "reference_day") {
  await page.goto(`/dispatch?scenario=${scenario}`);
  await expect(page.getByRole("heading", { name: "Make heat at noon. Use it into the evening." })).toBeVisible();
  await expect(page.getByTestId("readout").or(page.getByTestId("infeasible-plan"))).toBeVisible();
}
