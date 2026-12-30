import { describe, expect, it } from "vitest"
import { settledStatements, type StatementRow, type StatementWaiver } from "@/lib/finance/entities"
import { parseSelection, selectionHref, toggleValue } from "@/lib/finance/filter-selection"

describe("page filters", () => {
  it("adds and removes one value without touching the others", () => {
    const two = toggleValue(toggleValue({ account: ["a"], year: ["2030"] }, "account", "b"), "year", "2029")
    expect(two).toEqual({ account: ["a", "b"], year: ["2030", "2029"] })
    expect(selectionHref("/x", two)).toBe("/x?account=a&account=b&year=2030&year=2029")
    expect(selectionHref("/x", toggleValue(two, "account", "a"), { sort: "date-asc", q: undefined })).toBe("/x?sort=date-asc&account=b&year=2030&year=2029")
    expect(selectionHref("/x", { account: [], year: [] })).toBe("/x")
  })

  it("reads one or many values and drops unknown ones", () => {
    const options = { account: ["a", "b", "c"], year: ["2030", "2029"] }
    expect(parseSelection({ account: ["b", "a", "x"], year: "2030" }, options)).toEqual({ account: ["a", "b"], year: ["2030"] })
    expect(parseSelection({}, options)).toEqual({ account: [], year: [] })
  })
})

it("lists settled months newest first, without those that got a statement or belong to hidden accounts", () => {
  const waiver: StatementWaiver = { reason: "no_activity", note: "Not used" }
  const waivers = new Map(["a 2030-01", "a 2030-02", "b 2030-03", "gone 2030-03"].map((key) => [key, waiver]))
  const added = [{ accountId: "a", period: "2030-02", kind: "Statements" } as StatementRow]
  expect(settledStatements([{ id: "a" }, { id: "b" }], added, waivers)).toEqual([
    { accountId: "b", period: "2030-03", waiver }, { accountId: "a", period: "2030-01", waiver },
  ])
})
