import { describe, expect, it } from "vitest"
import { displayName } from "@/lib/finance/names"
import { merchantKey } from "@/lib/finance/merchants"

describe("transaction names", () => {
  it("prefers the transaction's own name, then its merchant's, then the automatic one, then the statement text", () => {
    const text = "SYNTHETIC CAFE #12 TORONTO ON"
    const merchants = new Map([[merchantKey(text), { name: "Corner cafe", auto: false }]])
    expect(displayName(text, "Team lunch", merchants)).toEqual({ name: "Team lunch", renamed: "transaction" })
    expect(displayName(text, null, merchants)).toEqual({ name: "Corner cafe", renamed: "merchant" })
    expect(displayName(text, null, new Map([[merchantKey(text), { name: "Synthetic Cafe", auto: true }]]))).toEqual({ name: "Synthetic Cafe", renamed: "auto" })
    expect(displayName(text, null, new Map())).toEqual({ name: text })
    const padded = "SYNTHETIC CAFE   QUIET TOWN"
    expect(displayName(padded, null, merchants)).toEqual({ name: "Corner cafe", renamed: "merchant" })
    expect(displayName(padded, null, new Map())).toEqual({ name: "SYNTHETIC CAFE QUIET TOWN" })
  })
})
