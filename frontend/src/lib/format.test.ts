import { describe, expect, it } from "vitest";
import { formatRemaining } from "./format";

describe("formatRemaining", () => {
  it("formats whole minutes", () => {
    expect(formatRemaining(5 * 60 * 1000)).toBe("5:00");
  });

  it("pads seconds under 10", () => {
    expect(formatRemaining(65 * 1000)).toBe("1:05");
  });

  it("clamps negative/expired durations to 0:00", () => {
    expect(formatRemaining(-5000)).toBe("0:00");
  });

  it("floors partial seconds rather than rounding up", () => {
    expect(formatRemaining(1999)).toBe("0:01");
  });
});
