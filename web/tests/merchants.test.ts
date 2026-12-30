import { execFileSync } from "node:child_process"
import path from "node:path"
import { describe, expect, it } from "vitest"
import { closeLedgerPools, withLedger } from "@/lib/finance/ledger"
import { merchantKey, merchantLabel } from "@/lib/finance/merchants"

const REPO = path.resolve(__dirname, "..", "..")
const PYTHON = path.join(REPO, ".venv", "bin", "python")

/** finance.merchants.merchant_key over a list of descriptions (stdin JSON → stdout JSON). */
function pythonKeys(descriptions: string[]): string[] {
  const script = "import json,sys; from finance.sorting.merchants import merchant_key; print(json.dumps([merchant_key(d) for d in json.load(sys.stdin)]))"
  return JSON.parse(execFileSync(PYTHON, ["-c", script], { cwd: REPO, encoding: "utf8", input: JSON.stringify(descriptions), maxBuffer: 64 << 20 }))
}

// Synthetic shapes of the statement noise merchant_key collapses (no real merchants or people).
const SAMPLES = [
  "SYNTHETIC CAFE #1234 TORONTO ON",
  "SYNTH MKTP CA*AB12CD34E    WWW.SYNTH.CA ON Retail and Grocery",
  "SQ *SYNTHETIC BAKERY       Toronto",
  "e-Transfer sent Pat Example AB12CD",
  "VISA DEBIT RETAIL PURCHASE SYNTHETIC SHOP 123456",
  "INTL VISA DEB RETAIL PURCHASE SYNTH STORE 9 12.50 USD @ 1.3712",
  "RETAIL PURCHASE 000123 SYNTHETIC MART",
  "PRESTO FARE/AB12345",
  "TST-SYNTHETIC GRILL        NORTH YORK ON",
  "PAYPAL *SYNTHSOFT 4029357733 CA",
  "SYNTHETIC HOTEL AMSTERDAM",
  "SYNTH-MONT-ROYAL",
  "  12345  ",
  "",
]

describe("merchant keys", () => {
  it("match finance/sorting/merchants.py merchant_key for statement-shaped samples", () => {
    expect(SAMPLES.map(merchantKey)).toEqual(pythonKeys(SAMPLES))
  })

  it("formats keys as readable labels", () => {
    expect(merchantLabel("SYNTH MKTP CA*")).toBe("Synth Mktp Ca*")
    expect(merchantLabel("E-TRANSFER SENT PAT")).toBe("E-Transfer Sent Pat")
  })

  it.runIf(process.env.FINANCE_LIVE_CHECK === "1")("match Python for every live description (opt-in)", async () => {
    const rows = await withLedger((db) => db.prepare("SELECT description FROM transactions").all())
    await closeLedgerPools()
    const descriptions = rows.map((r) => String(r.description))
    const expected = pythonKeys(descriptions)
    const mismatches = descriptions.filter((d, i) => merchantKey(d) !== expected[i])
    expect(mismatches.length, "descriptions whose keys differ from Python").toBe(0)
  })
})
