import { describe, expect, it } from "vitest"
import { byPeriod, byStage, foundLabel, periodText, stageSummary, uploadStage } from "@/lib/finance/upload-state"

describe("upload stages", () => {
  it("puts what needs the person first and never hides a failed file", () => {
    expect(uploadStage({ status: "ready", job: null }, 0)).toBe("ready")
    expect(uploadStage({ status: "ready", job: null }, 2)).toBe("you")
    expect(uploadStage({ status: "ready", job: "queued" }, 0)).toBe("working")
    expect(uploadStage({ status: "unreadable", job: null }, 0)).toBe("you")
    expect(uploadStage({ status: "needs_account", job: null }, 0)).toBe("you")
    expect(uploadStage({ status: "imported", job: null }, 0)).toBe("done")
    expect(uploadStage({ status: "imported", job: null }, 1)).toBe("you")
    const items = [{ id: 1, stage: "working" as const }, { id: 2, stage: "you" as const }, { id: 3, stage: "ready" as const }, { id: 4, stage: "you" as const }]
    expect(items.toSorted(byStage).map((i) => i.id)).toEqual([4, 2, 3, 1])
    expect(stageSummary(items.map((i) => i.stage))).toBe("2 need you · 1 ready to import · 1 in progress")
  })

  it("names an account from the file without repeating the bank", () => {
    expect(foundLabel({ bank: "CIBC", name: "Chequing", endings: ["4567"] })).toBe("CIBC Chequing ending 4567")
    expect(foundLabel({ bank: "CIBC", name: "CIBC Smart Account" })).toBe("CIBC Smart Account")
    expect(foundLabel({})).toBeNull()
  })

  it("says the year once", () => {
    expect(periodText("2030-01-01", "2030-01-31")).toMatch(/^Jan\.? 1 – Jan\.? 31, 2030$/)
    expect(periodText("2029-12-15", "2030-01-14")).toMatch(/2029.*2030/)
    expect(periodText(undefined, "2030-01-14")).toBeNull()
  })

  it("lists finished uploads by the period they cover, latest first", () => {
    const u = (id: number, start?: string, end?: string, createdAt = "2030-06-01T00:00:00Z") => ({ id, start, end, createdAt })
    const list = [u(1, "2030-01-01", "2030-01-31"), u(2, "2030-02-05", "2030-03-04"), u(3, "2030-02-01", "2030-02-28"), u(4, "2030-02-10", "2030-02-28"), u(5, undefined, undefined, "2030-02-15T00:00:00Z")]
    expect(list.sort(byPeriod).map((x) => x.id)).toEqual([2, 4, 3, 5, 1])
  })
})
