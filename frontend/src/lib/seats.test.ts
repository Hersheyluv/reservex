import { describe, expect, it } from "vitest";
import { groupByRow } from "./seats";
import type { Seat } from "../types";

function makeSeat(overrides: Partial<Seat>): Seat {
  return {
    id: overrides.id ?? `${overrides.row_label}-${overrides.seat_number}`,
    event_id: "event-1",
    section_id: "section-1",
    row_label: "A",
    seat_number: 1,
    price_cents: 1000,
    status: "available",
    version: 0,
    ...overrides,
  };
}

describe("groupByRow", () => {
  it("groups seats by row_label", () => {
    const seats = [
      makeSeat({ row_label: "A", seat_number: 1 }),
      makeSeat({ row_label: "B", seat_number: 1 }),
      makeSeat({ row_label: "A", seat_number: 2 }),
    ];
    const rows = groupByRow(seats);
    expect([...rows.keys()]).toEqual(["A", "B"]);
    expect(rows.get("A")).toHaveLength(2);
    expect(rows.get("B")).toHaveLength(1);
  });

  it("sorts each row by seat_number", () => {
    const seats = [
      makeSeat({ row_label: "A", seat_number: 3 }),
      makeSeat({ row_label: "A", seat_number: 1 }),
      makeSeat({ row_label: "A", seat_number: 2 }),
    ];
    const rows = groupByRow(seats);
    expect(rows.get("A")!.map((s) => s.seat_number)).toEqual([1, 2, 3]);
  });
});
