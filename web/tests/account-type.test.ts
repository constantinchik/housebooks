import { describe, expect, it } from "vitest"
import { accountType } from "@/lib/finance/account-config"

describe("accountType", () => {
  it("lets a card's kind decide credit or prepaid, whatever the name or old setting says", () => {
    expect(accountType("CARD", "prepaid_card", "Synthetic Prepaid")).toBe("credit_card")
    expect(accountType("PREPAID_CARD", "credit_card", "Synthetic Visa Card")).toBe("prepaid_card")
  })
  it("never guesses a card for an account of another kind", () => {
    expect(accountType("CASH", undefined, "Synthetic Card Account")).toBe("other")
    expect(accountType("CASH", "chequing", "Synthetic Chequing")).toBe("chequing")
  })
  it("still guesses from the name when an account has no kind", () => {
    expect(accountType(null, undefined, "Synthetic Visa")).toBe("credit_card")
  })
})
