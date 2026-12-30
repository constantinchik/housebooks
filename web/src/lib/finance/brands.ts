import { BRAND_DEFAULTS } from "./brand-defaults"
import { PREFIXES } from "./merchants"

/**
 * Which brand a shop's name belongs to. The app ships with well-known brands (brand-defaults.ts); the admin changes
 * them or adds others for the household (Admin → Brands, table brand_settings), and those win.
 *
 * A name a brand goes by matches at the start of the shop's name, by whole words: `uber` finds "Uber trip".
 * `"metro"` in quotes is the whole name only, and `*esso` finds the word anywhere. The longest one wins, so
 * "Uber Eats" isn't Uber.
 */
export type BrandSetting = { id: string; name: string | null; match: string[] | null; color: string | null; logo: string | null; hidden: boolean }
export type Brand = {
  id: string; name: string; color: string; match: string[]
  /** Where its logo is; none for a brand of the household's own without one. */
  src: string | null
  hidden: boolean
  /** Ships with the app; otherwise the household added it. */
  builtIn: boolean
  edited: boolean
}
type Entry = { brand: Brand; whole: boolean }
export type BrandIndex = { brands: Brand[]; start: Map<string, Entry[]>; anywhere: { words: string; brand: Brand }[]; longest: number; seen: Map<string, Brand | undefined> }

const PLAIN_COLOR = "#64748b"

/** "McDonald's #12" → "mcdonalds 12": lower case, no accents, no leading "the", and only spaces between words. */
export function brandWords(text: string): string {
  return text.toLowerCase().replace(/ł/g, "l").normalize("NFKD").replace(/[\u0300-\u036f'’`]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim().replace(/^the (?=.)/, "")
}

export const defaultMatch = (id: string) => BRAND_DEFAULTS[id]?.[2].split(", ") ?? []

export function brandList(settings: readonly BrandSetting[] = []): Brand[] {
  const changed = new Map(settings.map((s) => [s.id, s]))
  const built = (id: string, own?: BrandSetting): Brand => {
    const [name, color] = BRAND_DEFAULTS[id] ?? [id, PLAIN_COLOR]
    const builtIn = id in BRAND_DEFAULTS
    return {
      id, name: own?.name ?? name, color: own?.color ?? color, match: own?.match ?? defaultMatch(id),
      src: own?.logo ? `/api/brand-logo/${id}?v=${own.logo.slice(0, 8)}` : builtIn ? `/brands/${id}.webp` : null,
      hidden: own?.hidden ?? false, builtIn, edited: Boolean(own),
    }
  }
  // The household's own come first, so they win over a built-in brand with the same name.
  return [...settings.map((s) => built(s.id, s)), ...Object.keys(BRAND_DEFAULTS).filter((id) => !changed.has(id)).map((id) => built(id))]
}

export function brandIndex(settings: readonly BrandSetting[] = []): BrandIndex {
  const index: BrandIndex = { brands: brandList(settings), start: new Map(), anywhere: [], longest: 1, seen: new Map() }
  for (const brand of index.brands) {
    for (const name of brand.match) {
      const words = brandWords(name)
      if (!words) continue
      if (name.startsWith("*")) index.anywhere.push({ words, brand })
      else {
        index.start.set(words, [...(index.start.get(words) ?? []), { brand, whole: /^["“”].*["“”]$/.test(name) }])
        index.longest = Math.max(index.longest, words.split(" ").length)
      }
    }
  }
  return index
}

function lookUp(index: BrandIndex, words: string[]): Brand | undefined {
  for (let n = Math.min(words.length, index.longest); n > 0; n--) {
    const found = index.start.get(words.slice(0, n).join(" "))?.find((entry) => !entry.whole || n === words.length)
    if (found) return found.brand
  }
  const text = ` ${words.join(" ")} `
  return index.anywhere.find((entry) => text.includes(` ${entry.words} `))?.brand
}

/** The brand of the first text that has one: the name shown, then the statement text. Hidden brands are found too. */
export function findBrand(index: BrandIndex, ...texts: (string | null | undefined)[]): Brand | undefined {
  for (const text of texts) {
    if (!text) continue
    if (!index.seen.has(text)) {
      const words = brandWords(text.replace(PREFIXES, "")).split(" ").filter(Boolean)
      const wordy = words.filter((word) => !/\p{N}/u.test(word))
      // "METRO 012": without the branch number the name is whole.
      index.seen.set(text, lookUp(index, words) ?? (wordy.length < words.length ? lookUp(index, wordy) : undefined))
    }
    const brand = index.seen.get(text)
    if (brand) return brand
  }
  return undefined
}
