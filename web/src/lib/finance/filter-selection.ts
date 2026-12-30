import type { Search } from "./filters"

/** Values chosen per URL parameter; a missing or empty list means "all". */
export type FilterSelection = Record<string, string[]>

/** Read from the URL, keeping only values that exist (in the options' order). */
export function parseSelection(search: Search, options: Record<string, readonly string[]>): FilterSelection {
  return Object.fromEntries(Object.entries(options).map(([key, values]) => {
    const wanted = new Set([search[key] ?? []].flat())
    return [key, values.filter((value) => wanted.has(value))]
  }))
}

export function toggleValue(selection: FilterSelection, key: string, value: string): FilterSelection {
  const values = selection[key] ?? []
  return { ...selection, [key]: values.includes(value) ? values.filter((v) => v !== value) : [...values, value] }
}

/** The page with a selection applied; `rest` holds parameters that aren't filters (sort, search). */
export function selectionHref(base: string, selection: FilterSelection, rest: Search = {}): string {
  const pairs = Object.entries({ ...rest, ...selection }).flatMap(([key, value]) => [value ?? []].flat().filter(Boolean).map((v) => [key, v]))
  return pairs.length ? `${base}?${new URLSearchParams(pairs)}` : base
}
