import { describe, expect, it } from "vitest";

import { links, nextLink, resolveTicker } from "./links";
import { rankCompanies } from "./search";

describe("link groups", () => {
  it("a linked panel follows the group, an unlinked one its own ticker", () => {
    links.setGroups({ red: "NVDA" });
    expect(resolveTicker({ link: "red", ticker: "AAPL" }, links.get())).toBe("NVDA");
    expect(resolveTicker({ link: null, ticker: "AAPL" }, links.get())).toBe("AAPL");
    links.setGroup("red", "MSFT");
    expect(resolveTicker({ link: "red", ticker: "AAPL" }, links.get())).toBe("MSFT");
  });

  it("the colour cycle returns to unlinked", () => {
    expect(nextLink(null)).toBe("red");
    expect(nextLink("red")).toBe("blue");
    expect(nextLink("amber")).toBeNull();
  });
});

describe("command line search", () => {
  const companies = [
    { ticker: "NVDA", name: "NVIDIA CORP", cik: 1, id: "nvda" },
    { ticker: "NVR", name: "NVR INC", cik: 2, id: "nvr" },
    { ticker: "AAPL", name: "Apple Inc.", cik: 3, id: "aapl" },
    { ticker: "APP", name: "AppLovin Corp", cik: 4, id: "app" },
  ];

  it("exact ticker first, then prefix, then name", () => {
    expect(rankCompanies(companies, "nvda").map((c) => c.ticker)).toEqual(["NVDA"]);
    expect(rankCompanies(companies, "app").map((c) => c.ticker)).toEqual(["APP", "AAPL"]);
    expect(rankCompanies(companies, "nvidia").map((c) => c.ticker)).toEqual(["NVDA"]);
  });
});
