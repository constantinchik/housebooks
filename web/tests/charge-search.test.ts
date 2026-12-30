import { describe, expect, it } from "vitest"
import { searchCharges, type Searchable } from "../src/lib/finance/charge-search"

const row = (id: string, date: string, amount: number, name: string, account = "Test Visa"): Searchable =>
  ({ id, date, amount, name, description: name.toUpperCase(), account })
const rows = [
  row("T0001", "2030-07-01", 5226, "Sample Pizza"),
  row("T0002", "2030-07-02", 5300, "Café Exemple"),
  row("T0012", "2030-08-15", 20340, "Island Kayak Rentals"),
  row("T0123", "2030-08-16", 4068, "Island Kayak Rentals", "Other Bank"),
  row("T0124", "2030-07-01", -5226, "Payment Received"),
]
const wanted = { amount: 5226, date: "2030-07-01" }
const ids = (query: string, w = wanted) => searchCharges(rows, query, w).map((r) => r.id)

describe("searchCharges", () => {
  it("suggests the closest charges when nothing is typed", () => expect(ids("").slice(0, 2)).toEqual(["T0001", "T0002"]))
  it("puts an exact ID first", () => {
    expect(ids("t0012")[0]).toBe("T0012")
    expect(ids("T01")).toEqual(["T0123", "T0124"])
  })
  it("forgives typos, accents and spacing", () => {
    expect(ids("piza")).toEqual(["T0001"])
    expect(ids("kaykas")).toHaveLength(0)
    expect(ids("kaayk")).toHaveLength(2)
    expect(ids("cafe")).toEqual(["T0002"])
    expect(ids("samplepizza")).toEqual(["T0001"])
  })
  it("needs every word, and reads amounts, dates and accounts", () => {
    expect(ids("kayak other")).toEqual(["T0123"])
    expect(ids("kayak pizza")).toEqual([])
    expect(ids("$203.40")).toEqual(["T0012"])
    expect(ids("52.26")).toEqual(["T0001", "T0124"])
    expect(ids("kayak 2030-08-16")).toEqual(["T0123"])
    expect(ids("july pizza")).toEqual(["T0001"])
  })
  it("orders equal fits by closeness to the receipt", () => {
    expect(ids("kayak", { amount: 4068, date: "2030-08-15" })).toEqual(["T0123", "T0012"])
  })
})
