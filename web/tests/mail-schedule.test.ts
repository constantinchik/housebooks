import { describe, expect, it } from "vitest"
import { mailSchedule } from "@/lib/finance/mail-schedule"

const zone = "America/Toronto"
const at = (local: string) => new Date(`${local}-05:00`)
const plain = (text: string | null) => text?.replace(/\s/g, " ")

describe("mail schedule", () => {
  it("says tomorrow once today's read happened", () => {
    const got = mailSchedule(at("2030-01-15T06:00:20").toISOString(), false, zone, at("2030-01-15T09:00:00"))
    expect(plain(got.last)).toBe("today at 6:00 a.m.")
    expect(got.next).toBe("tomorrow at 6:00 a.m.")
  })
  it("says today before the run hour", () => {
    const got = mailSchedule(at("2030-01-14T06:00:20").toISOString(), false, zone, at("2030-01-15T05:00:00"))
    expect(plain(got.last)).toBe("yesterday at 6:00 a.m.")
    expect(got.next).toBe("today at 6:00 a.m.")
  })
  it("is about to run when asked for or overdue", () => {
    expect(mailSchedule(null, false, zone, at("2030-01-15T09:00:00"))).toEqual({ last: null, next: "within a minute" })
    expect(mailSchedule(at("2030-01-15T06:00:20").toISOString(), true, zone, at("2030-01-15T09:00:00")).next).toBe("within a minute")
  })
  it("names an older day and survives a bad zone", () => {
    const got = mailSchedule(at("2030-01-02T06:00:00").toISOString(), false, "Nowhere/None", at("2030-01-15T09:00:00"))
    expect(plain(got.last)).toBe("Jan 2 at 11:00 a.m.")
  })
})
