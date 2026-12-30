import { describe, expect, it } from "vitest"
import { containedText, ruleFrom } from "@/lib/finance/rule-text"

describe("rule text", () => {
  it("turns plain text into a pattern and back", () => {
    const rule = ruleFrom({ mode: "contains", value: "  A.B  (Cafe) ", kind: "spending", category: "Fun", account: "", note: "" })
    expect(rule).toEqual({ pattern: "A\\.B \\(Cafe\\)", kind: "spending", category: "Fun", reason: "Added in Settings" })
    expect(new RegExp(rule.pattern!).test("x A.B (Cafe) y")).toBe(true)
    expect(containedText(rule.pattern!)).toBe("A.B (Cafe)")
  })
  it("leaves real expressions alone", () => {
    for (const pattern of ["^PRESTO", "a|b", "x.*y", "\\d+"]) expect(containedText(pattern)).toBeUndefined()
  })
  it("drops the category unless it is spending", () => {
    expect(ruleFrom({ mode: "merchant", value: "SYN", kind: "income", category: "Fun", account: "a", note: "n" })).toEqual({ merchant: "SYN", kind: "income", account: "a", reason: "n" })
  })
})
