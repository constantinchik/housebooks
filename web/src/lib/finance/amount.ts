/**
 * What someone typed, in hundredths, exactly: "1,234.56", "1.234,56", "1 234,56 €" and "−40". The last comma or point is the
 * decimal one when one or two digits follow it; with three it separates thousands, so "1,234" and "1.234" are the same number.
 */
export function parseAmount(text: string): number | undefined {
  const clean = text.replace(/[\p{Sc}\s'’]/gu, "").replace("−", "-")
  const match = /^(-?)(\d+|\d{1,3}(?:([.,])\d{3})(?:\3\d{3})*)(?:([.,])(\d{1,2}))?$/.exec(clean)
  if (!match || (match[3] && match[3] === match[4])) return undefined
  const result = Number(match[2].replace(/[.,]/g, "")) * 100 + Number((match[5] ?? "").padEnd(2, "0"))
  return Number.isSafeInteger(result) ? (match[1] && result ? -result : result) : undefined
}
