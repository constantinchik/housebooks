import { describe, expect, it } from "vitest"
import { OTHER_CHOICES, automaticType, categoryIndex, sameType } from "@/lib/finance/categories"
import { CATEGORIES } from "./categories"

const untouched = { category: false, kind: false }

describe("type choices", () => {
  it("offers every category and every type that isn't spending, once", () => {
    const labels = [...CATEGORIES.choices, ...OTHER_CHOICES].map(CATEGORIES.typeLabel)
    expect(labels).toEqual([...CATEGORIES.list.map((c) => c.name), "Card payment", "Income", "Own transfer", "Crypto purchase", "Crypto sale", "Removed"])
    expect(new Set(labels).size).toBe(labels.length)
  })

  it("ignores a leftover category on a row that isn't spending", () => {
    expect(sameType({ kind: "income", category: "C0013" }, { kind: "income", category: null })).toBe(true)
    expect(sameType({ kind: "spending", category: "C0013" }, { kind: "spending", category: null })).toBe(false)
  })

  it("finds what the rules decided before a person changed the row", () => {
    expect(automaticType({ kind: "spending", category: "C0013", overridden: untouched, automatic: {} })).toBeUndefined()
    expect(automaticType({ kind: "income", category: null, overridden: { category: true, kind: true }, automatic: { kind: "spending", category: "C0006" } })).toEqual({ kind: "spending", category: "C0006" })
    expect(automaticType({ kind: "spending", category: "C0013", overridden: { category: true, kind: false }, automatic: { category: null } })).toEqual({ kind: "spending", category: null })
  })
})

describe("a changed list", () => {
  const changed = categoryIndex([
    { id: "C0002", name: "Eating", meaning: "", icon: "utensils", color: 2, removed: false, movedTo: null, originalName: "Food & Drink" },
    { id: "C0005", name: "Fun", meaning: "", icon: "party-popper", color: 5, removed: true, movedTo: null, originalName: "Fun" },
    { id: "C0004", name: "Digital", meaning: "", icon: "tag", color: 4, removed: true, movedTo: "C0002", originalName: "Digital" },
  ])

  it("shows new names everywhere and still reads old history", () => {
    expect([changed.name("C0002"), changed.slug("C0002"), changed.past("Food & Drink"), changed.past("C0002")]).toEqual(["Eating", "eating", "C0002", "C0002"])
  })

  it("follows a category to where it was moved", () => {
    expect([changed.past("Digital"), changed.past("C0004"), changed.name("C0004")]).toEqual(["C0002", "C0002", "Digital"])
  })

  it("names a removed category but no longer offers it", () => {
    expect([changed.name("C0005"), changed.past("Fun"), changed.fromSlug("fun")]).toEqual(["Fun", null, undefined])
    expect(changed.choices).toEqual([{ kind: "spending", category: "C0002" }])
  })
})
