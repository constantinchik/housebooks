import { describe, expect, it } from "vitest"
import { costPerDay, listInventory, parseInventorySort, purchaseReceipts, purchaseReview, reviewPriority, sortInventory } from "../src/lib/finance/purchases"
import { scratch } from "./pg"

type Scratch = Awaited<ReturnType<typeof scratch>>

async function ledger(): Promise<Scratch> {
  const db = await scratch()
  await db.exec(`
    CREATE TABLE records (id TEXT, kind TEXT, status TEXT, merchant TEXT, date TEXT,
      amount_minor BIGINT, currency TEXT, extra_json TEXT, source_json TEXT, superseded_by TEXT);
    CREATE TABLE items (id TEXT, name TEXT, category TEXT, quantity BIGINT, record_id TEXT, extra_json TEXT, position BIGINT);
    CREATE TABLE inventory_photos (item_id TEXT);
    CREATE TABLE item_archives (item_id TEXT, reason TEXT, ended_on TEXT, sold_minor BIGINT, currency TEXT);
    CREATE TABLE accounts (id TEXT, name TEXT, institution TEXT);
    CREATE TABLE transactions (id TEXT, date TEXT, amount_minor BIGINT, currency TEXT, description TEXT, account_id TEXT, kind TEXT DEFAULT 'spending', accepted_category TEXT);
    CREATE TABLE links (id TEXT, record_id TEXT, transaction_id TEXT, status TEXT, evidence_json TEXT);
    CREATE TABLE travel_bookings (record_id TEXT, destination TEXT, start_date TEXT, end_date TEXT, group_id TEXT);
    CREATE TABLE record_inventory (record_id TEXT, ordinal BIGINT, payload_json TEXT);
  `)
  return db
}

async function order(db: Scratch, id: string, quantity: number, descriptions: string[], amount = 12345) {
  const line_items = descriptions.map((description) => ({ description, quantity, line_amount: null }))
  await db.exec("INSERT INTO records VALUES (?, 'order_confirmation', 'parsed_order', 'Merchant', ?, ?, 'CAD', ?, NULL, NULL)",
    id, "2030-03-04", amount, JSON.stringify({ line_items, mail_purchase: true }))
  for (const [i, description] of descriptions.entries()) {
    await db.exec("INSERT INTO items VALUES (?, ?, 'Technology', ?, ?, '{}', ?)", `${id}-${i}`, description, quantity, id, i)
  }
}

describe("Inventory order pricing", () => {
  it("uses a labeled total only for a single unit and preserves exact item prices", async () => {
    const db = await ledger()
    try {
      await order(db, "R0001", 1, ["Gadget"])
      await order(db, "R0002", 1, ["Gadget", "Cable"])
      await order(db, "R0003", 2, ["Gadget"])
      await order(db, "R0004", 1, ["Cable"])
      await db.exec(`UPDATE items SET extra_json='{"line_amount":"20.00"}' WHERE record_id='R0004'`)
      const items = (await listInventory(db.db))
      expect(items.find((i) => i.recordId === "R0001")).toMatchObject({ amount: null, orderTotal: 12345 })
      expect(items.filter((i) => ["R0002", "R0003"].includes(i.recordId)).every((i) => i.orderTotal === null)).toBe(true)
      expect(items.find((i) => i.recordId === "R0004")).toMatchObject({ amount: "20.00", orderTotal: null })
    } finally { await db.close() }
  })
})

describe("Inventory order links", () => {
  it("shows verified merchant destinations and skips unrelated links", async () => {
    const db = await ledger()
    try {
      const amazon = "https://www.amazon.ca/your-orders/order-details?orderID=123-1234567-1234567"
      const newegg = `https://www.newegg.com/mr/${"a".repeat(16)}/${"b".repeat(225)}`
      const links = [amazon, newegg, `${amazon}&key=secret`, amazon.replace(".ca", ".ca.example")]
      for (const [index, link] of links.entries()) {
        const id = `R000${index + 1}`
        await order(db, id, 1, ["Gadget"])
        await db.exec("UPDATE records SET extra_json=jsonb_set(extra_json::jsonb,'{order_url}',to_jsonb(?::text))::text WHERE id=?", link, id)
      }
      const orderUrls = (await listInventory(db.db)).map((item) => item.orderUrl)
      expect(orderUrls.filter(Boolean).sort()).toEqual([amazon, newegg])
    } finally { await db.close() }
  })
})

describe("Inventory browsing", () => {
  it("sorts by price with unpriced items last either way", async () => {
    const db = await ledger()
    try {
      await order(db, "R0001", 1, ["Gadget"], 5000)
      await order(db, "R0002", 1, ["Cable"], 900)
      await order(db, "R0003", 2, ["Lamp"])
      const items = await listInventory(db.db)
      expect(sortInventory(items, "amount-desc").map((i) => i.name)).toEqual(["Gadget", "Cable", "Lamp"])
      expect(sortInventory(items, "amount-asc").map((i) => i.name)).toEqual(["Cable", "Gadget", "Lamp"])
      expect(sortInventory(items, "name-asc").map((i) => i.name)).toEqual(["Cable", "Gadget", "Lamp"])
      expect(sortInventory(items, "name-desc").map((i) => i.name)).toEqual(["Lamp", "Gadget", "Cable"])
      const shops = items.map((i) => ({ ...i, merchant: i.name === "Gadget" ? null : `Shop ${i.name}` }))
      expect(sortInventory(shops, "merchant-desc").map((i) => i.name)).toEqual(["Lamp", "Cable", "Gadget"])
      expect([parseInventorySort("merchant-asc"), parseInventorySort("x-asc"), parseInventorySort(["name-asc"])]).toEqual(["merchant-asc", "date-desc", "date-desc"])
    } finally { await db.close() }
  })

  it("names what came in the same order and whether the charge is known", async () => {
    const db = await ledger()
    try {
      await order(db, "R0001", 1, ["Gadget", "Cable"])
      const soon = await listInventory(db.db, new Date("2030-03-10"))
      expect(soon.find((i) => i.name === "Gadget")).toMatchObject({ charge: "waiting", sameOrder: [{ name: "Cable" }] })
      expect((await listInventory(db.db, new Date("2030-05-10")))[0].charge).toBe("unmatched")
      await db.exec(`INSERT INTO accounts VALUES ('A', 'Card', 'Bank');
        INSERT INTO transactions VALUES ('T0001', '2030-03-04', 12345, 'CAD', 'MERCHANT', 'A');
        INSERT INTO links VALUES ('L0001', 'R0001', 'T0001', 'review', '{}')`)
      expect((await listInventory(db.db))[0].charge).toBe("review")
      await db.exec("UPDATE links SET status='confirmed'")
      expect((await listInventory(db.db))[0].charge).toBe("linked")
    } finally { await db.close() }
  })
})

describe("Cost per day", () => {
  const item = { amount: "1200.00", orderTotal: null, currency: "CAD", date: "2030-01-01", archive: null }

  it("spreads the price over the days owned so far", () => {
    expect(costPerDay(item, "2030-01-31")).toEqual({ cents: 4000, days: 30 })
    expect(costPerDay(item, "2030-01-01")).toEqual({ cents: 120000, days: 1 })
    expect(costPerDay({ ...item, amount: null }, "2030-01-31")).toBeNull()
    expect(costPerDay({ ...item, date: null }, "2030-01-31")).toBeNull()
  })

  it("stops when the item is archived and takes off what it sold for", () => {
    const sold = { reason: "sold" as const, endedOn: "2030-01-11", sold: 20000, currency: "CAD" }
    expect(costPerDay({ ...item, archive: sold }, "2031-01-01")).toEqual({ cents: 10000, days: 10 })
    expect(costPerDay({ ...item, archive: { ...sold, reason: "broken", sold: 0 } }, "2031-01-01")).toEqual({ cents: 12000, days: 10 })
    expect(costPerDay({ ...item, currency: null, archive: sold }, "2031-01-01")).toBeNull()
  })

  it("reads the archive from the ledger", async () => {
    const db = await ledger()
    try {
      await order(db, "R0001", 1, ["Gadget", "Cable"])
      await db.exec("INSERT INTO item_archives VALUES ('R0001-0', 'sold', '2030-04-01', 2500, 'CAD')")
      const items = await listInventory(db.db)
      expect(items.find((i) => i.name === "Gadget")?.archive).toEqual({ reason: "sold", endedOn: "2030-04-01", sold: 2500, currency: "CAD" })
      expect(items.find((i) => i.name === "Cable")?.archive).toBeNull()
    } finally { await db.close() }
  })
})

describe("Purchase review", () => {
  it("routes actionable matches separately from waiting purchases and shows the strongest charge first", async () => {
    const db = await ledger()
    try {
      await order(db, "R0001", 1, ["Gadget"])
      await order(db, "R0002", 1, ["Cable"])
      await db.exec(`
        INSERT INTO accounts VALUES ('A', 'Card', 'Bank');
        INSERT INTO transactions VALUES ('T0001', '2030-03-04', 12000, 'CAD', 'SAME MERCHANT', 'A'),
          ('T0002', '2030-03-05', 12345, 'CAD', 'SAME MERCHANT', 'A');
        INSERT INTO links VALUES ('L0001', 'R0001', 'T0001', 'review', '{"same_amount":false,"same_currency":true,"merchant":true,"days":0}'),
          ('L0002', 'R0001', 'T0002', 'review', '{"same_amount":true,"same_currency":true,"merchant":true,"days":1}');
        INSERT INTO records VALUES ('R0003','unsupported','needs_review',NULL,NULL,NULL,NULL,'{"mail_purchase":true}',NULL,NULL);
      `)
      const byId = new Map((await purchaseReview(db.db, new Date("2030-03-10"))).map((r) => [r.id, r]))
      const candidates = byId.get("R0001")?.matches ?? []
      expect(byId.get("R0001")?.queue).toBe("matches")
      expect(candidates.map((candidate) => candidate.transactionId)).toEqual(["T0002", "T0001"])
      expect(reviewPriority(candidates[0])).toBeGreaterThan(reviewPriority(candidates[1]))
      expect(byId.get("R0002")?.queue).toBe("waiting")
      expect(byId.has("R0003")).toBe(false) // charged nothing: nothing to decide
      const later = new Map((await purchaseReview(db.db, new Date("2030-05-10"))).map((r) => [r.id, r.queue]))
      expect([later.get("R0001"), later.get("R0002")]).toEqual(["matches", "unmatched"])
      // The transaction page lists each receipt once, confirmed matches first (DISTINCT + ORDER BY on Postgres).
      await db.exec("INSERT INTO links VALUES ('L0003', 'R0002', 'T0002', 'confirmed', '{}')")
      const receipts = await purchaseReceipts(db.db, "T0002")
      expect(receipts.map((r) => r.id)).toEqual(["R0002", "R0001"])
    } finally { await db.close() }
  })
})
