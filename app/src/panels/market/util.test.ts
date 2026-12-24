import { describe, expect, it } from "vitest";

import { changeColor, parseFilter, signedPct } from "./util";

describe("market panel helpers", () => {
  it("heat map colour", () => {
    expect(changeColor(0)).toBe("#30363d");
    expect(changeColor(0.03)).toBe("#2ea043");
    expect(changeColor(0.5)).toBe("#2ea043"); // clamped
    expect(changeColor(-0.03)).toBe("#da3633");
    expect(changeColor(null)).toBe("#1a202b");
  });

  it("signed percentage", () => {
    expect(signedPct(0.0123)).toBe("+1.2%");
    expect(signedPct(-0.004)).toBe("-0.4%");
    expect(signedPct(null)).toBe("–");
  });

  it("filter value", () => {
    expect(parseFilter("")).toBeUndefined();
    expect(parseFilter(" 12.5 ")).toBe(12.5);
    expect(parseFilter("1,000")).toBe(1000);
    expect(parseFilter("1 000")).toBe(1000);
    expect(parseFilter("abc")).toBeUndefined();
  });
});
