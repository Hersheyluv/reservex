import type { Seat } from "../types";

export function groupByRow(seats: Seat[]): Map<string, Seat[]> {
  const rows = new Map<string, Seat[]>();
  for (const seat of seats) {
    const row = rows.get(seat.row_label) ?? [];
    row.push(seat);
    rows.set(seat.row_label, row);
  }
  for (const row of rows.values()) row.sort((a, b) => a.seat_number - b.seat_number);
  return rows;
}
