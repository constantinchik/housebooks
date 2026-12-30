import "server-only"
import path from "node:path"
import { withLedger, type Db, type Row } from "./ledger"
import { PrivateFileError, privateRoot, resolveInside } from "./private-files"

/**
 * Account presentation (display name, type, logo, card art, colour, order, statement schedule),
 * stored per account in the ledger (schema 17, `account_settings`) and edited in the app; the
 * database shows only the viewer's accounts. Image paths are relative to the private folder.
 * (Before schema 17 this was the private accounts.json; `parseAccountConfig` still reads that shape.)
 */

export const ACCOUNT_TYPES = ["chequing", "savings", "credit_card", "prepaid_card", "wallet", "investment", "other"] as const
export type AccountType = (typeof ACCOUNT_TYPES)[number]
export type ImageKind = "logo" | "logo-dark" | "card"

export type AccountPresentation = {
  displayName?: string
  type?: AccountType
  /** Relative to the config file's folder. */
  logo?: string
  /** Optional logo for the dark theme, when the normal one would vanish on a dark background. */
  logoDark?: string
  /** The institution's sign-in page for this account (https only). */
  onlineBanking?: string
  cardArt?: string
  color?: string
  order?: number
  /** First statement month ("YYYY-MM") to expect, for accounts whose first statement isn't in yet. */
  statementsFrom?: string
  /** Months between statements: 1 monthly (default), 3 quarterly, 6 half-yearly, 12 yearly. */
  statementEvery?: number
  /** Hidden from the Accounts list and the statement checklist. */
  archived?: boolean
}

const IMAGE_EXTENSIONS = new Set([".png", ".jpg", ".jpeg", ".webp", ".svg"])
const COLOR = /^#[0-9a-f]{3,8}$/i

function text(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined
}

function image(value: unknown): string | undefined {
  const file = text(value)
  return file && IMAGE_EXTENSIONS.has(path.extname(file).toLowerCase()) && !path.isAbsolute(file) ? file : undefined
}

function httpsUrl(value: unknown): string | undefined {
  const raw = text(value)
  if (!raw) return undefined
  try {
    const url = new URL(raw)
    return url.protocol === "https:" && !url.username && !url.password ? url.toString() : undefined
  } catch {
    return undefined
  }
}

/** Parse and validate; unknown or invalid fields are dropped, never fatal. */
export function parseAccountConfig(raw: unknown): Record<string, AccountPresentation> {
  const accounts = raw && typeof raw === "object" ? (raw as { accounts?: unknown }).accounts : undefined
  if (!accounts || typeof accounts !== "object" || Array.isArray(accounts)) return {}
  const result: Record<string, AccountPresentation> = {}
  for (const [id, value] of Object.entries(accounts as Record<string, unknown>)) {
    if (!value || typeof value !== "object") continue
    const v = value as Record<string, unknown>
    const type = text(v.type)
    result[id] = {
      displayName: text(v.displayName),
      type: (ACCOUNT_TYPES as readonly string[]).includes(type ?? "") ? (type as AccountType) : undefined,
      logo: image(v.logo),
      logoDark: image(v.logoDark),
      onlineBanking: httpsUrl(v.onlineBanking),
      cardArt: image(v.cardArt),
      color: text(v.color) && COLOR.test(String(v.color)) ? String(v.color) : undefined,
      order: typeof v.order === "number" && Number.isFinite(v.order) ? v.order : undefined,
      statementsFrom: /^\d{4}-(0[1-9]|1[0-2])$/.test(text(v.statementsFrom) ?? "") ? text(v.statementsFrom) : undefined,
      statementEvery: [1, 2, 3, 4, 6, 12].includes(v.statementEvery as number) ? (v.statementEvery as number) : undefined,
    }
  }
  return result
}

/** Settings rows → presentation, validated the same way as the old file. */
export function presentationFromRows(rows: Row[]): Record<string, AccountPresentation> {
  const accounts: Record<string, unknown> = {}
  for (const r of rows) {
    accounts[String(r.account_id)] = {
      displayName: r.display_name, type: r.type, logo: r.logo, logoDark: r.logo_dark, cardArt: r.card_art, color: r.color,
      order: r.sort_order === null || r.sort_order === undefined ? undefined : Number(r.sort_order), onlineBanking: r.online_banking,
      statementsFrom: r.statements_from, statementEvery: r.statement_every === null || r.statement_every === undefined ? undefined : Number(r.statement_every),
    }
  }
  const parsed = parseAccountConfig({ accounts })
  for (const r of rows) if (Number(r.archived) === 1 && parsed[String(r.account_id)]) parsed[String(r.account_id)].archived = true
  return parsed
}

export async function readAccountConfig(db: Db): Promise<Record<string, AccountPresentation>> {
  return presentationFromRows(await db.prepare("SELECT * FROM account_settings").all())
}

/** Presentation of every account the viewer may see. */
export async function loadAccountConfig(): Promise<Record<string, AccountPresentation>> {
  try {
    return await withLedger((db) => readAccountConfig(db))
  } catch {
    return {} // unreadable: plain names and monograms (the page itself reports ledger problems)
  }
}

/** The image file for an account, resolved safely inside the private folder. */
export async function accountImagePath(id: string, kind: ImageKind, env: Readonly<Record<string, string | undefined>> = process.env): Promise<string> {
  const config = (await loadAccountConfig())[id]
  const relative = kind === "logo" ? config?.logo : kind === "logo-dark" ? config?.logoDark : config?.cardArt
  if (!relative) throw new PrivateFileError("No image configured", 404)
  return resolveInside(privateRoot(env), relative)
}

/** How an account is shown. A card's kind decides credit or prepaid; other accounts use their "Shown as" setting or a guess
 *  from the name, which never makes a non-card kind into a card. */
export function accountType(plan: string | null | undefined, configured: AccountType | undefined, name: string): AccountType {
  if (plan === "CARD") return "credit_card"
  if (plan === "PREPAID_CARD") return "prepaid_card"
  const type = configured ?? inferAccountType(name)
  return plan && (type === "credit_card" || type === "prepaid_card") ? "other" : type
}

/** Best guess when the config doesn't say. */
export function inferAccountType(name: string): AccountType {
  if (/prepaid/i.test(name)) return "prepaid_card"
  if (/visa|master ?card|amex|card/i.test(name)) return "credit_card"
  if (/chequing|checking/i.test(name)) return "chequing"
  if (/savings/i.test(name)) return "savings"
  if (/wallet/i.test(name)) return "wallet"
  if (/\b(TFSA|RRSP|FHSA|RESP|RRIF|LIRA)\b|invest|brokerage/i.test(name)) return "investment"
  return "other"
}

export const ACCOUNT_TYPE_LABELS: Record<AccountType, string> = {
  chequing: "Chequing",
  savings: "Savings",
  credit_card: "Credit card",
  prepaid_card: "Prepaid card",
  wallet: "Wallet",
  investment: "Investment account",
  other: "Account",
}
