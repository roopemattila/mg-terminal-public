import { describe, expect, it } from "vitest";

import { dcfValue } from "./dcf";

// Reference values from Python's ui/finance.dcf_value (the same case in tests/test_api_fin.py).
describe("dcfValue", () => {
  it("matches the Python calculation", () => {
    const a = dcfValue(127.006e9, 0.1, 5, 0.025, 0.09, -38.199e9, 24.147e9)!;
    expect(a.perShare).toBeCloseTo(115.42971333948856, 9);
    expect(a.terminalShare).toBeCloseTo(0.7625668878448674, 12);
    expect(a.enterprise / 2749082288008.6304).toBeCloseTo(1, 12);
    const b = dcfValue(5e9, -0.05, 8, 0.01, 0.12, 2e9, 1.3e9)!;
    expect(b.perShare).toBeCloseTo(23.65813712297906, 9);
    expect(b.terminalShare).toBeCloseTo(0.37554162669833135, 12);
    const c = dcfValue(5e9, 0.3, 10, 0.04, 0.06, 0, 1e9)!;
    expect(c.perShare).toBeCloseTo(2182.8687158955513, 7);
  });

  it("returns null when the discount rate does not exceed growth", () => {
    expect(dcfValue(1, 0.1, 5, 0.09, 0.09, 0, 1)).toBeNull();
    expect(dcfValue(1, 0.1, 5, 0.02, 0.09, 0, 0)).toBeNull();
  });
});
