import { describe, expect, it } from "vitest"
import { dateRange, dayCount, groupDates, parseGroupSort, sortGroups } from "@/lib/finance/group-table"
import type { GroupSummary } from "@/lib/finance/groups"

const group = (name: string, more: Partial<GroupSummary> = {}): GroupSummary => ({
  id: name, name, description: null, color: null, emoji: null, photo: null, startDate: null, endDate: null, archived: false, createdAt: "", count: 0, spending: {}, ...more,
})

describe("groups table", () => {
  it("says the month and year once when both ends share them", () => {
    expect(dateRange("2030-03-04", "2030-03-12")).toBe("Mar 4 – 12, 2030")
    expect(dateRange("2030-03-28", "2030-04-03")).toBe("Mar 28 – Apr 3, 2030")
    expect(dateRange("2029-12-28", "2030-01-03")).toBe("Dec 28, 2029 – Jan 3, 2030")
    expect(dateRange("2030-03-04", "2030-03-04")).toBe("Mar 4, 2030")
    expect(dayCount("2030-03-04", "2030-03-12")).toBe(9)
  })

  it("never shows dates backwards", () => {
    expect(groupDates({ startDate: "2030-05-01", endDate: null, firstDate: "2030-01-02", lastDate: "2030-01-02" })).toEqual({ start: "2030-05-01", end: "2030-05-01" })
    expect(groupDates({ startDate: null, endDate: "2030-01-01", firstDate: "2030-02-01", lastDate: "2030-02-03" })).toEqual({ start: "2030-01-01", end: "2030-01-01" })
    expect(groupDates({ startDate: null, endDate: null })).toEqual({ start: undefined, end: undefined })
  })

  it("sorts each way, keeping groups without the value last", () => {
    const groups = [group("B", { startDate: "2030-01-01", spending: { CAD: 1000 } }), group("Empty"), group("A", { startDate: "2030-02-01", spending: { USD: 900 } })]
    const names = (sort: string, rate?: number) => sortGroups(groups, sort, rate ? { USD: rate } : {}).map((g) => g.name)
    expect(names("date-desc")).toEqual(["A", "B", "Empty"])
    expect(names("date-asc")).toEqual(["B", "A", "Empty"])
    expect(names("amount-desc", 1.4)).toEqual(["A", "B", "Empty"])
    expect(names("amount-asc", 1.4)).toEqual(["B", "A", "Empty"])
    expect(names("name-asc")).toEqual(["A", "B", "Empty"])
    expect(names("name-desc")).toEqual(["Empty", "B", "A"])
    expect(parseGroupSort("count-asc")).toBe("count-asc")
    expect(parseGroupSort(["x"])).toBe("date-desc")
  })
})
