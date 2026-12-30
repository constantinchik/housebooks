import { categoryIndex, type Category } from "@/lib/finance/categories"

const category = (id: string, name: string, color: number, removed = false): Category => ({ id, name, meaning: name, icon: "tag", color, removed, movedTo: null, originalName: name })

/** A few of the categories a new ledger starts with. */
export const CATEGORIES = categoryIndex([
  category("C0001", "Housing & Utilities", 1), category("C0002", "Food & Drink", 2), category("C0003", "Shopping", 3),
  category("C0005", "Fun", 5), category("C0006", "Travel", 6), category("C0013", "Cash", 13),
])
