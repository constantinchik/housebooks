import { describe, expect, it } from "vitest"
import { byStage, byUpload, foundLabel, periodText, stageSummary, uploadStage } from "@/lib/finance/upload-state"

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

  it("lists finished uploads with the last one added first, and brings back a correction that waits for the person", () => {
    const u = (id: number, createdAt: string) => ({ id, createdAt })
    expect([u(1, "2030-02-01T00:00:00Z"), u(2, "2030-03-01T00:00:00Z"), u(3, "2030-03-01T00:00:00Z")].sort(byUpload).map((x) => x.id)).toEqual([3, 2, 1])
    const fix = (state: "asks" | "proposed" | "done" | "queued", job: "queued" | null = null) => uploadStage({ status: "imported", job, fix: { state, said: ["x"] } }, 0)
    expect([fix("asks"), fix("proposed"), fix("done"), fix("queued", "queued")]).toEqual(["you", "you", "done", "done"])
  })
})
