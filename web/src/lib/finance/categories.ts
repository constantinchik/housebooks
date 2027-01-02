/** A budget category as kept in the ledger (finance/sorting/categories.py). Rows refer to its id; the rest can change. */
export type Category = { id: string; name: string; /** What belongs in it: the AI sorts by this. */ meaning: string; icon: string; /** A slot of the chart palette: --series-N. */ color: number; removed: boolean; /** When removed: the category everything went to. */ movedTo: string | null; /** What history from before schema 30 calls it. */ originalName: string | null }

/** Spending without a category, as a bucket next to the category ids. */
export const UNCATEGORIZED = "uncategorized"
/** A category id, or UNCATEGORIZED. */
export type Bucket = string

/** Kinds that are never spending. card_settlement is reported separately, like Python's `settlement`. */
export const EXCLUDED_KINDS = [
  "income",
  "internal_transfer",
  "asset_acquisition",
  "asset_disposal",
  "not_real",
] as const
export const SETTLEMENT_KIND = "card_settlement"

export const NOT_SPENDING_LABELS: Record<string, string> = {
  card_settlement: "Card payments",
  income: "Income",
  internal_transfer: "Transfers between my accounts",
  asset_acquisition: "Crypto purchases",
  asset_disposal: "Crypto sales",
  not_real: "Removed, not real",
}

export const bucketOf = (category: string | null): Bucket => category || UNCATEGORIZED

export const isCategoryId = (value: unknown): value is string => typeof value === "string" && /^C\d{4,}$/.test(value)

/** What a shop or booking without a charge most likely is; only picks its stand-in icon. */
export const SHOPPING = "C0003"
export const TRAVEL = "C0006"

export function isSpendingKind(kind: string): boolean {
  return kind !== SETTLEMENT_KIND && !(EXCLUDED_KINDS as readonly string[]).includes(kind)
}

/** What a transaction is, as one choice: a budget category for spending, or a type that isn't spending. */
export type TypeChoice = { kind: string; category: string | null }

export const spendingOn = (category: Bucket): TypeChoice => ({ kind: "spending", category: category === UNCATEGORIZED ? null : category })

export const OTHER_CHOICES: TypeChoice[] = Object.keys(NOT_SPENDING_LABELS).map((kind) => ({ kind, category: null }))

/** One transaction's type, short enough for a chip (the labels above head whole groups). */
const TYPE_NAMES: Record<string, string> = {
  card_settlement: "Card payment", income: "Income", internal_transfer: "Own transfer", asset_acquisition: "Crypto purchase", asset_disposal: "Crypto sale", not_real: "Removed",
}

const slugOf = (name: string) => name.toLowerCase().replace(/&/g, " ").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

/** The categories and how to show them. Server code gets one from loadCategories, components from useCategories. */
export function categoryIndex(all: readonly Category[]) {
  const byId = new Map(all.map((c) => [c.id, c]))
  const list = all.filter((c) => !c.removed)
  const buckets: Bucket[] = [...list.map((c) => c.id), UNCATEGORIZED]
  const name = (bucket: Bucket) => bucket === UNCATEGORIZED ? "Uncategorized" : byId.get(bucket)?.name ?? "Unknown category"
  return {
    all, list,
    /** Every active category in order, then Uncategorized. */
    buckets,
    get: (id: Bucket) => byId.get(id),
    name,
    /** What a category is called in links. */
    slug: (bucket: Bucket) => slugOf(name(bucket)),
    fromSlug: (slug: string) => buckets.find((bucket) => slugOf(name(bucket)) === slug),
    /** The active category an older value means: an id or a name from before schema 30, followed to where it was moved. Null: gone. */
    past: (value: string) => {
      let found = byId.get(value) ?? all.find((c) => c.originalName === value)
      for (let i = 0; found?.removed && i < all.length; i++) found = found.movedTo ? byId.get(found.movedTo) : undefined
      return found && !found.removed ? found.id : null
    },
    typeLabel: ({ kind, category }: TypeChoice) => isSpendingKind(kind) ? name(bucketOf(category)) : TYPE_NAMES[kind] ?? kind.replace(/_/g, " "),
    choices: list.map((c): TypeChoice => ({ kind: "spending", category: c.id })),
  }
}
export type Categories = ReturnType<typeof categoryIndex>

export function sameType(a: TypeChoice, b: TypeChoice): boolean {
  return a.kind === b.kind && (!isSpendingKind(a.kind) || (a.category || null) === (b.category || null))
}

type Decided = TypeChoice & { overridden: { category: boolean; kind: boolean }; automatic: { category?: string | null; kind?: string } }

/** What the rules had decided before a person changed the row; undefined when nobody did. */
export function automaticType(row: Decided): TypeChoice | undefined {
  if (!row.overridden.category && !row.overridden.kind) return undefined
  return {
    kind: row.overridden.kind ? (row.automatic.kind ?? row.kind) : row.kind,
    category: row.overridden.category ? (row.automatic.category ?? null) : row.category,
  }
}
