import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"
import { CreditUtilization } from "@/components/finance/credit-utilization"
import { TransactionEdits } from "@/components/finance/transactions/transaction-edits"
import { TransactionList } from "@/components/finance/transactions/transaction-list"
import { TransactionsCard } from "@/components/finance/transactions/transactions-card"
import type { EntityTransaction } from "@/lib/finance/entities"
import { formatCents } from "@/lib/finance/money"
import { dayHeading } from "@/lib/finance/view"

const row: EntityTransaction = {
  id: "sample-1", date: "2026-05-03", description: "Example purchase", statementText: "Example purchase",
  currency: "CAD", amount: 12345, kind: "spending", category: null, bucket: "uncategorized", status: null,
  accountId: "sample-card", accountName: "Sample Card", institution: "Sample Bank", statementId: 7,
  statementPeriod: "2026-05", statementCount: 1, exportOnly: false, overridden: { category: false, kind: false },
  automatic: {}, groups: [],
}
const shell = (children: React.ReactNode) => renderToStaticMarkup(<TransactionEdits>{children}</TransactionEdits>)
const list = (props: Partial<React.ComponentProps<typeof TransactionList>>) => shell(<TransactionList rows={[row]} presentation={{}} groups={[]} {...props} />)
const scopeHeader = /<th\b[^>]*scope="row"/

function footer(html: string) {
  const section = html.match(/<tfoot\b[\s\S]*?<\/tfoot>/)?.[0]
  if (!section) throw new Error("Expected a table footer")
  return section
}

describe("finance table summaries", () => {
  it("totals each currency on its own line, naming the currency when there are several", () => {
    const html = list({ totals: { label: "Net total", detail: "All matches", sums: { CAD: 12345, USD: -678 } } })
    expect(html).toContain("All matches · CAD")
    expect(html).toContain("All matches · USD")
    expect(html).toContain(formatCents(-678, "USD"))
  })

  it("retains a zero total and shows the currency of a single non-CAD summary", () => {
    const summary = list({ rows: [{ ...row, currency: "USD" }], totals: { label: "Parsed net total", sums: { USD: 0 } } }).match(/<dl[\s\S]*<\/dl>/)![0]
    expect(summary).toContain("Parsed net total")
    expect(summary).toContain("USD")
    expect(summary).toContain(formatCents(0, "USD"))
    expect(list({ totals: { label: "Net total", sums: {} } })).not.toContain("<dl")
  })

  it("says what a row is, and that a person changed it", () => {
    expect(list({})).toContain("Needs review")
    const changed = list({ rows: [{ ...row, kind: "income", overridden: { category: false, kind: true }, automatic: { kind: "spending" } }] })
    expect(changed).toContain("Income")
    expect(changed).toContain("(changed by you)")
  })

  it("heads each day once, and puts the date on the row when the order isn't by day", () => {
    const rows = [row, { ...row, id: "sample-2" }, { ...row, id: "sample-3", date: "2026-05-02" }]
    expect(list({ rows, days: true }).match(/<h3/g)).toHaveLength(2)
    const flat = list({ rows })
    expect(flat).not.toContain("<h3")
    expect(flat).toContain(dayHeading(row.date))
  })

  it("lists every transaction and offers its accounts to filter by", () => {
    const rows = [row, { ...row, id: "sample-2", accountId: "sample-bank", accountName: "Sample Chequing", amount: -345 }]
    const html = shell(<TransactionsCard title="Transactions" rows={rows} currency="CAD" presentation={{}} groups={[]} empty="Nothing" />)
    expect(html.match(/href="\/transactions\/sample-/g)).toHaveLength(2)
    expect(html).toContain("2 transactions")
    expect(html).toContain(formatCents(12000, "CAD"))
    expect(html).toMatch(/aria-label="Accounts"[\s\S]*Sample Chequing/)
  })

  it("lists every card, most used first, including one without a statement yet", () => {
    const html = renderToStaticMarkup(createElement(CreditUtilization, {
      presentation: {}, currency: "CAD", named: false, unlimited: [], accounts: [{ id: row.accountId, name: row.accountName, institution: row.institution }, { id: "pending-card", name: "Pending Card", institution: "Sample Bank" }],
      months: [{ period: "2026-05", balance: 25000, limit: 200000, rate: 0.125, cards: [
        { id: "pending-card", balance: 0, limit: 100000, derived: false },
        { id: row.accountId, balance: 25000, limit: 100000, statementId: 7, period: "2026-05", derived: false },
      ] }],
    }))
    const body = html.match(/<tbody\b[\s\S]*?<\/tbody>/)![0]
    expect(body.match(/<tr\b/g)).toHaveLength(2)
    expect(body.indexOf(row.accountName)).toBeLessThan(body.indexOf("Pending Card"))
    expect(body).toContain("No statement yet")
    expect(body).toContain('href="/accounts/pending-card"')
    expect(body).toMatch(scopeHeader)
    expect(body).not.toContain("All cards with limits")
    const summary = footer(html)
    expect(summary).toMatch(scopeHeader)
    expect(summary).toContain("All cards with limits")
    expect(summary).toContain(formatCents(200000, "CAD"))
    expect(summary).toContain("13%")
  })
})
