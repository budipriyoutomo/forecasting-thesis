import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RunStepper } from "@/components/forecast/RunStepper";
import { deriveRunSteps } from "@/lib/runSteps";

const steps = deriveRunSteps({
  run: { status: "COMPLETED", n_products: 3, n_completed: 3, n_failed: 0, n_pending_selection: 0 },
  hasPlanning: true,
});

describe("RunStepper", () => {
  // 4 langkah (6 Des 2026: Reorder & gudang disembunyikan) sebaris baru di xl: di lg (1024px)
  // area konten di samping sidebar hanya ~720px, sehingga label/hint terpotong.
  it("4 langkah sebaris hanya mulai xl; di bawahnya 2 kolom", () => {
    render(<RunStepper steps={steps} active="evaluation" onChange={() => {}} />);
    const list = screen.getByRole("list");
    expect(list.getElementsByTagName("li")).toHaveLength(4);
    expect(list.className).toMatch(/\bxl:grid-cols-4\b/);
    expect(list.className).toMatch(/\bsm:grid-cols-2\b/);
    expect(list.className).not.toMatch(/\blg:grid-cols-4\b/);
  });
});
