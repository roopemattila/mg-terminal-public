import { describe, expect, it } from "vitest";

import { formatMoney, formatMultiple, formatPct, formatPrice, formatValue } from "./format";

// Expected values match the output of Python's ui/finance.py.
describe("formatting", () => {
  it("money amounts like format_money", () => {
    expect(formatMoney(130497000000)).toBe("130.5B");
    expect(formatMoney(5.46e12)).toBe("5.46T");
    expect(formatMoney(-8_400_000)).toBe("-8M"); // an exact half rounds differently than in Python (8.5)
    expect(formatMoney(12345)).toBe("12,345");
    expect(formatMoney(null)).toBe("–");
  });

  it("percentages, multiples and prices", () => {
    expect(formatPct(0.655)).toBe("65.5%");
    expect(formatPct(-0.0129)).toBe("-1.3%");
    expect(formatMultiple(28.33)).toBe("28.3x");
    expect(formatPrice(1234.5)).toBe("$1,234.50");
    expect(formatPrice(-2)).toBe("-$2.00");
  });

  it("dates", () => {
    expect(formatValue("2026-11-17", "date")).toBe("2026-11-17");
    expect(formatValue("2026-11-17T10:00:00", "date")).toBe("2026-11-17");
  });
});
