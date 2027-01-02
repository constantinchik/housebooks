import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

vi.mock("@/components/finance/entity", () => ({
  AccountMark: () => null,
  accountLabel: (name: string) => name,
  periodLabel: (period: string) => period,
}))
vi.mock("@/components/finance/settle-month-dialog", () => ({
  OverdueActions: ({ accountName, period }: { accountName: string; period: string }) =>
    createElement("button", null, `Settle ${accountName} ${period}`),
  UnsnoozeMonthButton: ({ accountName, period }: { accountName: string; period: string }) =>
    createElement("button", null, `Unsnooze ${accountName} ${period}`),
  UnsettleMonthButton: () => null,
}))

import { groupNextStatements, NextStatements } from "@/components/finance/statement-list"

describe("next statement actions", () => {
  const render = (period: string, ready: boolean, closes?: string, snoozedUntil?: string) => renderToStaticMarkup(createElement(NextStatements, {
    accounts: [{ id: "card", name: "Card", institution: "Bank" }],
    next: [{ accountId: "card", period, ready, closes, snoozedUntil }],
    today: "2030-03-11", presentation: {},
  }))

  it("offers settlement and a warning as soon as this month's predicted close has passed", () => {
    const html = render("2030-03", true, "2030-03-10")
    expect(html).toContain("Action needed")
    expect(html.match(/<summary[\s\S]*<\/summary>/)![0]).toContain("Overdue")
    expect(html).toContain("bg-warning-soft")
    expect(html).toContain("Settle Card 2030-03")
    expect(html.indexOf("</a>")).toBeLessThan(html.indexOf("<button"))
  })

  it("also offers settlement for a past month without a known closing date", () => {
    expect(render("2030-02", false)).toContain("Settle Card 2030-02")
  })

  it("keeps future statements free of warnings and settlement actions", () => {
    const html = render("2030-03", false, "2030-03-20")
    expect(html).not.toContain("Action needed")
    expect(html).not.toContain("Overdue")
    expect(html).not.toContain("Settle")
  })

  it("shows a snoozed month with its day and a way back, not as overdue", () => {
    const html = render("2030-02", false, "2030-03-18", "2030-03-18")
    expect(html).not.toContain("Overdue")
    expect(html).not.toContain("Action needed")
    expect(html).toContain("Snoozed until Mar 18")
    expect(html).toContain("Unsnooze Card 2030-02")
  })

  it("groups by closing day, overdue first", () => {
    const at = (accountId: string, closes: string | undefined, ready = false, period = "2030-03") => ({ accountId, period, closes, ready })
    const groups = groupNextStatements([at("late", "2030-03-02", true), at("a", "2030-03-11"), at("b", "2030-03-12"), at("c", "2030-03-31"), at("d", "2030-03-31"), at("old", undefined, false, "2030-02")], "2030-03-11")
    expect(groups.map((g) => [g.label, g.overdue, g.items.map((n) => n.accountId)])).toEqual([
      ["Overdue", true, ["late", "old"]], ["Today", false, ["a"]], ["Tomorrow", false, ["b"]], ["Mar 31", false, ["c", "d"]],
    ])
  })
})
