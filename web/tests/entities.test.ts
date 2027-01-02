import { execFileSync } from "node:child_process"
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs"
import { createHash } from "node:crypto"
import { tmpdir } from "node:os"
import path from "node:path"
import { afterAll, beforeAll, describe, expect, it } from "vitest"
import { parseAccountConfig, presentationFromRows } from "@/lib/finance/account-config"
import { accountCounts, balancesOf, getStatement, getTransaction, listAccounts, listStatements, missingPeriods, queryTransactions, statementChecklist, statementChecks, creditUtilization, limitAt, closingDay, nextStatements, type StatementRow } from "@/lib/finance/entities"
import { hidesNonSpending, parseTransactionFilter, parseTransactionSort } from "@/lib/finance/filters"
import { getGroup, groupBreakdown, groupOptions, listGroups } from "@/lib/finance/groups"
import { readNameFacts } from "@/lib/finance/transaction-review"
import { byMerchant } from "@/lib/finance/insights"
import { allSpendingTransactions, closeLedgerPools, withLedger } from "@/lib/finance/ledger"
import { merchantKey, merchantTransactionsHref } from "@/lib/finance/merchants"
import { PrivateFileError, readVerified, resolveInside } from "@/lib/finance/private-files"

import { PYTHON, REPO, fixtureLedger, open } from "./pg"

let dir: string
let ledgerPath: string
/** The fixture ledger's database URL. */
let ledger: string

function python(args: string[]): string {
  return execFileSync(PYTHON, args, { cwd: REPO, encoding: "utf8" })
}

const controls = (debit: number, credit: number) => JSON.stringify({ balances: [{ symbol: "CAD", opening: 10000, closing: 10000 + debit - credit, debit, credit }] })

beforeAll(async () => {
  dir = mkdtempSync(path.join(realpathSync(tmpdir()), "finance-entities-"))
  ledgerPath = path.join(dir, "ledger")
  ledger = fixtureLedger("make_ledger.py", ledgerPath)
  // Human overrides through the real write path (audited corrections rows).
  python(["-m", "finance", "ledger", "--db", ledgerPath, "correct", "transactions", "T0004", "accepted_category", "--value-json", '"Shopping"', "--reason", "Synthetic review"])
  python(["-m", "finance", "ledger", "--db", ledgerPath, "correct", "transactions", "T0014", "kind", "--value-json", '"internal_transfer"', "--reason", "Synthetic transfer"])
  // A group through the real Python module (audited), with two members.
  python(["-c", "import sys; from finance.ledger.database import LedgerDB; from finance.household import groups\nwith LedgerDB(sys.argv[1], create=False) as db:\n g = groups.create(db, name='Trip', color='#00a888', emoji='✈️', start_date='2030-01-01', end_date='2030-01-10')\n groups.add(db, g, ['T0001', 'T0002', 'T0010'])", ledgerPath])
  // Two card statements with a missing month between them (test-only setup).
  const { client, close } = await open(ledger)
  const meta = JSON.stringify({ archive_root: dir, registered_at: "2030-02-01T00:00:00+00:00" })
  const source = "INSERT INTO sources(id, account_id, kind, period, filename, sha256, archive_path, metadata_json) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)"
  await client.query(source, [1, "card", "Statements", "2029-11", "nov.pdf", "a".repeat(64), path.join(dir, "nov.pdf"), meta])
  await client.query(source, [2, "card", "Statements", "2030-01", "jan.pdf", "b".repeat(64), path.join(dir, "jan.pdf"), meta])
  await client.query("INSERT INTO statement_documents VALUES ($1,$2,$3,$4,$5,$6,$7,$8)", [2, "card", "synthetic-visa", "2029-12-28", "2030-01-27", "h", controls(2023, 90200), "test-v1"])
  const link = "INSERT INTO transaction_sources VALUES ($1,$2,$3,$4,$5)"
  await client.query(link, ["T0015", 1, 1, "r1", 0])
  for (const [i, id] of ["T0001", "T0002", "T0004", "T0007"].entries()) await client.query(link, [id, 2, i + 1, `r${i}`, 0])
  await close()
})

afterAll(async () => {
  await closeLedgerPools()
  rmSync(dir, { recursive: true, force: true })
})

describe("statements", () => {
  it("lists statements newest first with linked totals and parsed balances", async () => {
    const rows = (await withLedger(async (db) => (await listStatements(db)), ledger))
    expect(rows.map((r) => [r.id, r.period, r.transactions])).toEqual([[2, "2030-01", 4], [1, "2029-11", 1]])
    expect(rows[0].totals.CAD).toEqual({ out: 1234 + 789, in: 200 + 90000 })
    expect(rows[0].balance).toEqual({ symbol: "CAD", opening: 10000, closing: 10000 + 2023 - 90200, debit: 2023, credit: 90200 })
    expect(rows[1].balance).toBeUndefined()
  })

  it("checks that statements still add up in the ledger", async () => {
    const checks = (await withLedger(async (db) => (await statementChecks(db)), ledger))
    expect(checks.get(2)).toEqual({ state: "ok", note: "Adds up" })
    expect(checks.get(1)?.state).toBe("none")
  })

  it("filters by account and year", async () => {
    expect((await withLedger(async (db) => (await listStatements(db, { accounts: ["bank"] })), ledger))).toEqual([])
    expect((await withLedger(async (db) => (await listStatements(db, { accounts: ["card"], year: "2029" })), ledger)).map((r) => r.id)).toEqual([1])
  })

  it("returns one statement with its rows in date order", async () => {
    const statement = (await withLedger(async (db) => (await getStatement(db, 2)), ledger))!
    expect(statement.rows.map((r) => r.id)).toEqual(["T0001", "T0002", "T0004", "T0007"])
    expect(statement.archiveRoot).toBe(dir)
    expect((await withLedger(async (db) => (await getStatement(db, 99)), ledger))).toBeUndefined()
  })
})

describe("accounts", () => {
  it("counts statements and transactions and finds missing months", async () => {
    const accounts = (await withLedger(async (db) => (await listAccounts(db, "2030-06")), ledger))
    const card = accounts.find((a) => a.id === "card")!
    expect(card).toMatchObject({ statements: 2, firstPeriod: "2029-11", lastPeriod: "2030-01", missing: ["2029-12", "2030-02", "2030-03", "2030-04", "2030-05"], currency: "CAD" })
    expect(card.latestBalance).toEqual({ cents: 10000 + 2023 - 90200, symbol: "CAD", period: "2030-01", statementId: 2 })
    expect(card.endings).toEqual([])
    const writer = await open(ledger)
    await writer.client.query("INSERT INTO account_numbers(account_id,ending,seen) VALUES('card','1111','2029-03'),('card','2222','2030-01'),('card','3333',NULL)")
    const numbered = (await withLedger(async (db) => (await listAccounts(db, "2030-06")), ledger)).find((a) => a.id === "card")!
    await writer.client.query("DELETE FROM account_numbers")
    // An account whose statements come every three months misses only those months.
    await writer.client.query("INSERT INTO account_settings(account_id,statement_every,updated_at) VALUES('card',3,'2030-01-01')")
    const quarterly = (await withLedger(async (db) => (await listAccounts(db, "2030-06")), ledger)).find((a) => a.id === "card")!
    await writer.client.query("DELETE FROM account_settings WHERE account_id='card'")
    expect(quarterly.missing).toEqual(["2030-02", "2030-05"])
    await writer.close()
    expect(numbered.endings.map((n) => n.ending)).toEqual(["2222", "1111", "3333"])
    expect(card.transactions + accounts.find((a) => a.id === "bank")!.transactions).toBe(15)
  })
})

describe("transactions", () => {
  it("marks human overrides and keeps the automatic value", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, { overridden: true })), ledger))
    expect(page.rows.map((r) => r.id).sort()).toEqual(["T0004", "T0014"])
    const t4 = page.rows.find((r) => r.id === "T0004")!
    expect(t4).toMatchObject({ category: "C0003", overridden: { category: true, kind: false }, automatic: { category: null } })
    const t14 = page.rows.find((r) => r.id === "T0014")!
    expect(t14).toMatchObject({ kind: "internal_transfer", overridden: { category: false, kind: true }, automatic: { kind: "spending" } })
  })

  it("counts each account under the other filters, whichever accounts are chosen", async () => {
    const [all, income, statement] = await withLedger(async (db) => [await accountCounts(db, { account: ["card"] }), await accountCounts(db, { account: ["card"], kind: ["income"] }), await accountCounts(db, { statement: 2 })], ledger)
    expect(all.card + all.bank).toBe(15)
    expect(income).toEqual({ bank: 1 })
    expect(statement).toEqual({ card: 4 })
  })

  it("links each row to its account and first statement", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, { statement: 2 })), ledger))
    expect(page.rows.every((r) => r.accountId === "card" && r.statementId === 2 && r.statementPeriod === "2030-01")).toBe(true)
    expect(page.total).toBe(4)
  })

  it("leaves out what isn't spending unless it was asked for", async () => {
    const [spending, all] = await withLedger(async (db) => [await queryTransactions(db, { spendingOnly: true }), await queryTransactions(db, {})], ledger)
    expect(spending.rows.every((r) => !["card_settlement", "internal_transfer", "income", "asset_acquisition", "asset_disposal"].includes(r.kind))).toBe(true)
    expect(all.total - spending.total).toBe(5)
    expect(hidesNonSpending({})).toBe(true)
    expect(hidesNonSpending({ view: "show" })).toBe(false)
    expect(hidesNonSpending({ kinds: ["income"] })).toBe(false)
    expect(hidesNonSpending({ statement: 2 })).toBe(false)
    expect(hidesNonSpending({ statement: 2, view: "hide" })).toBe(true)
  })

  it("filters by category, needs-review, kind, dates and text", async () => {
    const ids = async (filter: Parameters<typeof queryTransactions>[1]) => (await withLedger(async (db) => (await queryTransactions(db, filter)), ledger)).rows.map((r) => r.id).sort()
    expect(await ids({ category: "shopping" })).toEqual(["T0004"])
    expect(await ids({ category: "needs-review" })).toEqual(["T0015"]) // T0004 was categorized by the override
    expect(await ids({ kind: "income" })).toEqual(["T0009"])
    expect(await ids({ from: "2030-01-10", to: "2030-01-11" })).toEqual(["T0008", "T0009"])
    expect((await ids({ q: "merchant 1" })).length).toBeGreaterThan(0)
    expect(await ids({ q: "100%" })).toEqual([]) // LIKE wildcards are escaped
    expect(await ids({ category: "not-a-category" })).toEqual([])
  })

  it("shows and finds automatic names, under names a person gave", async () => {
    const rows = async (q?: string) => (await withLedger(async (db) => (await queryTransactions(db, { q })), ledger)).rows
    const one = (await rows()).find((r) => r.id === "T0001")!
    const key = merchantKey("SYNTHETIC   MERCHANT 0") // as in the ledger, padded
    const { client, close } = await open(ledger)
    try {
      await client.query("INSERT INTO merchant_auto_names VALUES ('P0001', $1, 'Quiet Corner', 'ai', 1, 'x', '2030-01-01')", [key])
      expect((await rows("quiet corner")).find((r) => r.id === "T0001")).toMatchObject({ description: "Quiet Corner", statementText: one.statementText, renamed: "auto" })
      await client.query("INSERT INTO merchant_names(person_id, merchant_key, name, updated_at) VALUES ('P0001', $1, 'My corner', '2030-01-01')", [key])
      expect((await rows("my corner")).find((r) => r.id === "T0001")).toMatchObject({ description: "My corner", renamed: "merchant" })
    } finally {
      await client.query("DELETE FROM merchant_names")
      await client.query("DELETE FROM merchant_auto_names")
      await close()
    }
  })

  it("tells when a name was made, what the AI answered, and whether it may be asked", async () => {
    const facts = async () => (await withLedger(async (db) => (await readNameFacts(db, "T0001")), ledger))
    expect(await facts()).toMatchObject({ canAsk: true, auto: undefined, review: undefined })
    const { client, close } = await open(ledger)
    try {
      await client.query("INSERT INTO merchant_auto_names VALUES ('P0001', $1, 'Quiet Corner', 'rule', 1, 'x', '2030-01-01')", [merchantKey("SYNTHETIC   MERCHANT 0")])
      await client.query("INSERT INTO transaction_reviews(transaction_id, state, requested_at, held_json) VALUES ('T0001', 'queued', '2030-01-02', '{\"type\":\"you\"}')")
      expect(await facts()).toMatchObject({ canAsk: false, auto: { name: "Quiet Corner", source: "rule", at: "2030-01-01" }, review: { state: "queued", at: "2030-01-02", held: { type: "you" }, result: undefined } })
    } finally {
      await client.query("DELETE FROM merchant_auto_names")
      await client.query("DELETE FROM transaction_reviews")
      await close()
    }
  })

  it("pages and totals per currency", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, {}, { page: 2, pageSize: 10 })), ledger))
    expect(page).toMatchObject({ page: 2, pages: 2, total: 15 })
    expect(page.rows).toHaveLength(5)
    expect(Object.keys(page.sums).sort()).toEqual(["CAD", "USD"])
    expect((await withLedger(async (db) => (await queryTransactions(db, {}, { page: 99, pageSize: 10 })), ledger)).page).toBe(2)
  })

  it("sorts the full filtered result before paging and groups amounts by currency", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, {}, { sort: "amount", order: "desc", pageSize: 2 })), ledger))
    expect(page.rows.map((row) => row.id)).toEqual(["T0003", "T0008"])
    expect(page.total).toBe(15)
    expect(parseTransactionSort("constructor-asc")).toMatchObject({ sort: "date" })
  })

  it("finds precisely the merchant’s spending in the requested currency and months", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, { merchant: "SYNTHETIC", currency: "CAD", months: ["2029-12"] })), ledger))
    expect(page.rows.map((row) => row.id)).toEqual(["T0013", "T0012"])
  })

  it("finds every transaction behind a top merchant that has a name", async () => {
    const { client, close } = await open(ledger)
    try {
      await client.query("INSERT INTO merchant_auto_names VALUES ('P0001', $1, 'Quiet Corner', 'ai', 1, 'x', '2030-01-01')", [merchantKey("SYNTHETIC   MERCHANT 0")])
      const { top, found } = await withLedger(async (db) => {
        const top = byMerchant((await allSpendingTransactions(db)).filter((r) => r.currency === "CAD")).find((m) => m.label === "Quiet Corner")!
        const search = Object.fromEntries(new URLSearchParams(merchantTransactionsHref(top.key, ["CAD"], []).split("?")[1]))
        return { top, found: await queryTransactions(db, parseTransactionFilter(search)) }
      }, ledger)
      expect(top.count).toBeGreaterThan(0)
      expect(found).toMatchObject({ total: top.count, sums: { CAD: top.total } })
    } finally {
      await client.query("DELETE FROM merchant_auto_names")
      await close()
    }
  })

  it("shows the full correction history and statements of one transaction", async () => {
    const t = (await withLedger(async (db) => (await getTransaction(db, "T0004")), ledger))!
    expect(t.history.at(-1)).toMatchObject({ field: "accepted_category", from: null, to: "C0003", origin: "human", reason: "Synthetic review" })
    expect(t.statements.map((s) => s.id)).toEqual([2])
    expect(t.raw).toEqual({ i: 3 })
    expect((await withLedger(async (db) => (await getTransaction(db, "T9999")), ledger))).toBeUndefined()
  })
})

describe("groups", () => {
  it("summarizes a group's spending, members and categories", async () => {
    const group = (await withLedger(async (db) => (await getGroup(db, "G0001")), ledger))!
    expect(group).toMatchObject({ name: "Trip", color: "#00a888", emoji: "✈️", count: 3, startDate: "2030-01-01", archived: false })
    expect(group.spending).toEqual({ CAD: 1234 - 200 }) // T0010 is internal_transfer, not spending
    const breakdown = (await withLedger(async (db) => (await groupBreakdown(db, "G0001")), ledger))
    expect(breakdown).toEqual({ buckets: [{ bucket: "C0002", currency: "CAD", total: 1034, count: 2 }], notSpending: 1 })
    expect((await withLedger(async (db) => (await groupOptions(db)), ledger))).toEqual([{ id: "G0001", name: "Trip", emoji: "✈️" }])
    expect((await withLedger(async (db) => (await listGroups(db)), ledger)).map((g) => g.id)).toEqual(["G0001"])
  })

  it("filters transactions by group and lists each row's groups", async () => {
    const page = (await withLedger(async (db) => (await queryTransactions(db, { group: "G0001" })), ledger))
    expect(page.rows.map((r) => r.id).sort()).toEqual(["T0001", "T0002", "T0010"])
    expect(page.rows[0].groups).toEqual([{ id: "G0001", name: "Trip", color: "#00a888", emoji: "✈️" }])
    expect((await withLedger(async (db) => (await queryTransactions(db, { group: "G0009" })), ledger)).total).toBe(0)
  })
})

describe("helpers", () => {
  it("finds missing months across year ends", async () => {
    expect(missingPeriods(["2029-11", "2030-02", "2029-11"])).toEqual(["2029-12", "2030-01"])
    expect(missingPeriods(["2030-01"])).toEqual([])
  })

  it("builds the statement checklist from each account's first statement", async () => {
    const st = (id: number, accountId: string, period: string, kind = "Statements") =>
      ({ id, accountId, period, kind, accountName: accountId, institution: "X", filename: "", sha256: "", transactions: 0, assetRows: 0, totals: {} }) as StatementRow
    const months = statementChecklist(
      [{ id: "a", firstPeriod: "2029-11" }, { id: "b", firstPeriod: "2030-01" }, { id: "c" }],
      [st(1, "a", "2029-11"), st(2, "b", "2030-01"), st(3, "a", "2030-02"), st(4, "a", "2030-02", "Exports")],
      "2030-02",
    )
    expect(months.map((m) => m.period)).toEqual(["2030-02", "2030-01", "2029-12", "2029-11"])
    expect(months[0].items.map((i) => [i.accountId, i.status, i.statements.length])).toEqual([["a", "added", 1], ["b", "upcoming", 0]])
    expect(months[1]).toMatchObject({ added: 1, missing: 1, upcoming: 0 })
    expect(months[2].items).toHaveLength(1)
    expect(months[2].missing).toBe(1)
    expect(statementChecklist([{ id: "c" }], [], "2030-02")).toEqual([])
    const settled = statementChecklist([{ id: "a", firstPeriod: "2029-11" }], [st(1, "a", "2029-11")], "2030-01", new Map([["a 2029-12", { reason: "no_activity" as const }]]))
    expect(settled[1]).toMatchObject({ period: "2029-12", missing: 0, settled: 1 })
    expect(settled[1].items[0]).toMatchObject({ status: "settled", waiver: { reason: "no_activity" } })
    const planned = statementChecklist([{ id: "w", statementsFrom: "2030-01" }, { id: "q", statementsFrom: "2029-12", statementEvery: 3 }], [], "2030-03")
    expect(planned.map((m) => [m.period, m.items.map((i) => `${i.accountId}:${i.status}`)])).toEqual([
      ["2030-03", ["w:upcoming", "q:upcoming"]],
      ["2030-02", ["w:missing"]],
      ["2030-01", ["w:missing"]],
      ["2029-12", ["q:missing"]],
    ])
  })

  it("flags a current-month statement after its predicted close, until settled or imported", () => {
    const account = [{ id: "card", firstPeriod: "2030-01" }]
    const history = ["2030-01", "2030-02"].map((period, i) => ({
      id: i + 1, accountId: "card", period, periodEnd: `${period}-10`, kind: "Statements",
    }) as StatementRow)
    const checklist = (day: string, waivers = new Map()) => statementChecklist(account, history, "2030-03", waivers, day)
    expect(checklist("2030-03-09")[0]).toMatchObject({ missing: 0, upcoming: 1 })
    expect(checklist("2030-03-10")[0]).toMatchObject({ missing: 0, upcoming: 1 })
    expect(checklist("2030-03-11")[0]).toMatchObject({ missing: 1, upcoming: 0 })
    expect(checklist("2030-03-11")[0].items[0].status).toBe("missing")
    expect(checklist("2030-03-11", new Map([["card 2030-03", { reason: "other", note: "Empty statement" }]]))[0])
      .toMatchObject({ missing: 0, settled: 1 })
    expect(statementChecklist(account, [...history, { ...history[0], id: 3, period: "2030-03", periodEnd: "2030-03-10" }], "2030-03", new Map(), "2030-03-11")[0])
      .toMatchObject({ missing: 0, added: 1 })
    // No history means no invented closing day; month-end accounts stay upcoming on their closing day.
    expect(statementChecklist([{ id: "new", statementsFrom: "2030-03" }], [], "2030-03", new Map(), "2030-03-31")[0])
      .toMatchObject({ missing: 0, upcoming: 1 })
    expect(statementChecklist(account, [{ ...history[0], periodEnd: "2030-01-31" }], "2030-03", new Map(), "2030-03-31")[0])
      .toMatchObject({ missing: 0, upcoming: 1 })
  })

  it("keeps a snoozed month from being overdue until its day", () => {
    const account = [{ id: "card", firstPeriod: "2030-01" }]
    const history = [{ id: 1, accountId: "card", period: "2030-01", periodEnd: "2030-01-10", kind: "Statements" } as StatementRow]
    const snoozes = new Map([["card 2030-02", "2030-03-05"]])
    const at = (day: string) => ({
      month: statementChecklist(account, history, "2030-03", new Map(), day, snoozes)[1],
      next: nextStatements(account, history, new Map(), day, snoozes)[0],
    })
    expect(at("2030-03-04").month).toMatchObject({ missing: 0, upcoming: 1, items: [{ snoozedUntil: "2030-03-05" }] })
    expect(at("2030-03-04").next).toMatchObject({ period: "2030-02", closes: "2030-03-05", ready: false, snoozedUntil: "2030-03-05" })
    expect(at("2030-03-05").month).toMatchObject({ missing: 1, upcoming: 0 })
    expect(at("2030-03-05").next).toMatchObject({ closes: "2030-02-10", ready: true })
    expect(at("2030-03-05").next.snoozedUntil).toBeUndefined()
  })

  it("computes utilization against dated limits, from each card's limit date or first statement", async () => {
    const bal = (statementId: number, accountId: string, period: string, closing: number) => ({ statementId, accountId, period, periodEnd: `${period}-20`, closing, derived: false })
    const limits = new Map([
      ["a", [{ effectiveFrom: "2029-01-01", limit: 100_00 }, { effectiveFrom: "2030-02-01", limit: 200_00 }]],
      ["b", [{ effectiveFrom: "2029-12-15", limit: 300_00 }]],
      ["c", [{ effectiveFrom: "2030-03-01", limit: 50_00 }]],
    ])
    const months = creditUtilization(limits, [bal(1, "a", "2030-01", 50_00), bal(2, "a", "2030-02", -5_00), bal(3, "b", "2030-02", 100_00), bal(4, "b", "2030-03", 20_00), bal(5, "z", "2030-04", 9_00)])
    // "a" counts from its 2029 limit; "b" from Dec 2029 with nothing owed before its first statement; "c" never has a statement.
    expect(months[0]).toMatchObject({ period: "2029-04", balance: 0, limit: 100_00 }) // the last 12 months
    const tail = months.slice(-3).map((m) => [m.period, m.balance, m.limit])
    expect(tail).toEqual([["2030-01", 50_00, 400_00], ["2030-02", 100_00, 500_00], ["2030-03", 20_00, 550_00]])
    expect(months.find((m) => m.period === "2029-12")!.cards.map((c) => [c.id, c.statementId])).toEqual([["a", undefined], ["b", undefined]])
    expect(months.at(-1)!.cards[0]).toMatchObject({ id: "a", period: "2030-02", balance: 0 })
    // A card added after the last statement counts from its limit's month, but not before that month comes.
    const added = new Map([...limits, ["new", [{ effectiveFrom: "2030-05-10", limit: 70_00 }]]])
    const only = [bal(1, "a", "2030-01", 50_00)]
    expect(creditUtilization(added, only, "2030-04").at(-1)!.period).toBe("2030-03")
    expect(creditUtilization(added, only, "2030-05").at(-1)).toMatchObject({ period: "2030-05", balance: 50_00, limit: 520_00 })
    expect(creditUtilization(added, only, "2030-05").at(-1)!.cards.at(-1)).toEqual({ id: "new", balance: 0, limit: 70_00, derived: false })
    expect(limitAt([{ effectiveFrom: "2030-06-01", limit: 5 }], "2030-01-01")).toBe(5)
  })

  it("predicts each account's next statement from its closing days", async () => {
    expect(closingDay(["2030-01-31", "2030-02-28", "2030-03-31"])).toBe("end")
    expect(closingDay(["2030-01-03", "2030-02-02", "2030-03-03"])).toBe(3)
    expect(closingDay([])).toBeUndefined()
    const st = (id: number, accountId: string, period: string, periodEnd?: string) =>
      ({ id, accountId, period, periodEnd, kind: "Statements", accountName: accountId, institution: "X", filename: "", sha256: "", transactions: 0, assetRows: 0, totals: {} }) as StatementRow
    const next = nextStatements(
      [{ id: "card", firstPeriod: "2030-01" }, { id: "bank", firstPeriod: "2030-01" }, { id: "new", statementsFrom: "2030-04", statementEvery: 6 }],
      [st(1, "card", "2030-01", "2030-01-03"), st(2, "card", "2030-02", "2030-02-03"), st(3, "card", "2030-03", "2030-03-02"),
        st(4, "bank", "2030-01", "2030-01-31"), st(5, "bank", "2030-03", "2030-03-31")],
      new Map(),
      "2030-03-15",
    )
    // The bank's February statement is still missing, so that's its next one: closed already, ready to fetch.
    expect(next).toEqual([
      { accountId: "bank", period: "2030-02", closes: "2030-02-28", ready: true },
      { accountId: "card", period: "2030-04", closes: "2030-04-03", ready: false },
      { accountId: "new", period: "2030-04", closes: undefined, ready: false },
    ])
  })

  it("reads statement balances defensively", async () => {
    expect(balancesOf(null)).toEqual([])
    expect(balancesOf("not json")).toEqual([])
    expect(balancesOf(JSON.stringify({ balances: [{ symbol: "BTC", closing: 5 }, { closing: 1 }, "x"] }))).toEqual([{ symbol: "BTC", closing: 5, opening: undefined, debit: undefined, credit: undefined }])
  })

  it("parses URL filters and ignores malformed values", async () => {
    expect(parseTransactionFilter({ account: "card", statement: "12", from: "2030-01-01", to: "nope", overridden: "1", page: "3" })).toMatchObject({
      account: ["card"], statement: 12, from: "2030-01-01", to: undefined, category: [], kind: [], q: undefined, overridden: true, page: 3,
    })
    expect(parseTransactionFilter({ statement: "1; DROP", page: "-4" })).toMatchObject({ statement: undefined, page: 1 })
  })

  it("keeps only valid account presentation fields", async () => {
    expect(parseAccountConfig({ accounts: { a: { displayName: " Visa ", type: "credit_card", logo: "imgs/a.svg", cardArt: "/etc/passwd", color: "red", order: 2 }, b: "x" } })).toEqual({
      a: { displayName: "Visa", type: "credit_card", logo: "imgs/a.svg", cardArt: undefined, color: undefined, order: 2 },
    })
    expect(parseAccountConfig(null)).toEqual({})
    // Schema 17 rows: same validation, plus the archived flag.
    const rows = [{ account_id: "a", display_name: "Visa", type: "credit_card", logo: "AccountImages/x.png", logo_dark: null, card_art: "/etc/passwd",
      color: "#005daa", sort_order: 3, online_banking: "http://insecure", statements_from: "2030-01", statement_every: 3, archived: 1 }]
    expect(presentationFromRows(rows)).toEqual({ a: { displayName: "Visa", type: "credit_card", logo: "AccountImages/x.png", logoDark: undefined, cardArt: undefined,
      color: "#005daa", order: 3, onlineBanking: undefined, statementsFrom: "2030-01", statementEvery: 3, archived: true } })
    const links = parseAccountConfig({ accounts: { a: { onlineBanking: "https://bank.example/sign-in" }, b: { onlineBanking: "http://bank.example" }, c: { onlineBanking: "javascript:alert(1)" }, d: { onlineBanking: "https://u:p@bank.example" } } })
    expect([links.a.onlineBanking, links.b.onlineBanking, links.c.onlineBanking, links.d.onlineBanking]).toEqual(["https://bank.example/sign-in", undefined, undefined, undefined])
  })
})

describe("private files", () => {
  let root: string
  beforeAll(() => {
    root = path.join(dir, "private")
    mkdirSync(path.join(root, "Sources"), { recursive: true })
    writeFileSync(path.join(root, "Sources", "a.pdf"), "%PDF-synthetic")
    writeFileSync(path.join(dir, "outside.pdf"), "secret")
    symlinkSync(path.join(dir, "outside.pdf"), path.join(root, "Sources", "link.pdf"))
    symlinkSync(dir, path.join(root, "dirlink"))
  })

  const status = (fn: () => unknown) => {
    try {
      fn()
      return 200
    } catch (error) {
      return error instanceof PrivateFileError ? error.status : 500
    }
  }

  it("serves only regular files inside the root, never through symlinks", async () => {
    expect(resolveInside(root, path.join(root, "Sources", "a.pdf"))).toBe(path.join(root, "Sources", "a.pdf"))
    expect(resolveInside(root, "Sources/a.pdf")).toBe(path.join(root, "Sources", "a.pdf"))
    expect(status(() => resolveInside(root, "../outside.pdf"))).toBe(404)
    expect(status(() => resolveInside(root, path.join(dir, "outside.pdf")))).toBe(404)
    expect(status(() => resolveInside(root, "Sources/link.pdf"))).toBe(404)
    expect(status(() => resolveInside(root, "dirlink/outside.pdf"))).toBe(404)
    expect(status(() => resolveInside(root, "Sources"))).toBe(404)
    expect(status(() => resolveInside(root, "Sources/missing.pdf"))).toBe(404)
  })

  it("verifies the recorded SHA-256 and size limit", async () => {
    const file = path.join(root, "Sources", "a.pdf")
    const sha = createHash("sha256").update("%PDF-synthetic").digest("hex")
    expect(readVerified(file, sha, 1000).toString()).toBe("%PDF-synthetic")
    expect(status(() => readVerified(file, "0".repeat(64), 1000))).toBe(409)
    expect(status(() => readVerified(file, sha, 4))).toBe(413)
  })
})
