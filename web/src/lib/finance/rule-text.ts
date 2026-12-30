import type { Rule } from "./rules"

/** Rules match by merchant or by a regular expression; "contains" is a plain-text expression, so nobody needs to write one. */
export type RuleMode = "merchant" | "contains" | "pattern"

const SPECIAL = /[.*+?^${}()|[\]\\]/g

export function escapeText(text: string): string {
  return text.replace(SPECIAL, "\\$&")
}

/** The plain text a pattern looks for, or undefined when it is a real expression. */
export function containedText(pattern: string): string | undefined {
  const plain = pattern.replace(/\\([.*+?^${}()|[\]\\])/g, "$1")
  return pattern && escapeText(plain) === pattern ? plain : undefined
}

export function ruleFrom({ mode, value, kind, category, account, note }: { mode: RuleMode; value: string; kind: string; category: string; account: string; note: string }): Rule {
  const text = value.trim().replace(/\s+/g, " ")
  return {
    ...(mode === "merchant" ? { merchant: text } : { pattern: mode === "contains" ? escapeText(text) : value.trim() }),
    kind, ...(kind === "spending" && category ? { category } : {}), ...(account ? { account } : {}), reason: note.trim() || "Added in Settings",
  }
}
