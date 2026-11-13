import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Valued } from "@/components/ui/Valued";
import type { Valued as V } from "@/lib/types";

const v = (over: Partial<V> = {}): V => ({ value: 40334.0014, unit: "₹/day", provenance: "simulated", source: "batch_plan_reference", ...over });

afterEach(cleanup);

describe("Valued", () => {
  it("shows number, unit and the provenance chip", () => {
    const { container } = render(<Valued v={v()} />);
    expect(container.textContent).toContain("₹40,334");
    expect(container.textContent).toContain("/day");
    expect(screen.getByRole("button", { name: /SIM/ }).getAttribute("data-provenance")).toBe("simulated");
  });

  it("renders a red UNTAGGED chip when provenance is missing", () => {
    const bad = { value: 1, unit: "kW_th", source: null } as unknown as V;
    render(<Valued v={bad} />);
    expect(screen.getByRole("button", { name: /UNTAGGED/ }).getAttribute("data-provenance")).toBe("untagged");
  });

  it("renders UNTAGGED for an unknown provenance word", () => {
    render(<Valued v={v({ provenance: "sourced" as V["provenance"] })} />);
    expect(screen.getByRole("button", { name: /UNTAGGED/ })).toBeTruthy();
  });

  it("writes thermal and electric kW distinctly", () => {
    const { container } = render(<><Valued v={v({ value: 645, unit: "kW_th" })} /><Valued v={v({ value: 184, unit: "kW_e" })} /></>);
    const subs = [...container.querySelectorAll("sub")].map((s) => s.textContent);
    expect(subs).toEqual(["th", "e"]);
  });

  it("marks negative numbers and uses a true minus", () => {
    const { container } = render(<Valued v={v({ value: -822903, unit: "₹/yr" })} />);
    expect(container.textContent).toContain("−₹8.2 L");
    expect(container.querySelector(".text-peak")).not.toBeNull();
  });
});
