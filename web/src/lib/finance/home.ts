import { currencyName } from "./currencies"

/**
 * What the admin chose about money for everyone (Admin → Household). Like the time zone it is one value per install, so code
 * anywhere can ask for it: on the server withLedger refreshes it on every read, in the browser HouseholdMoney sets it.
 */
export type Home = {
  /** What totals are counted in. */
  currency: string
  /** Other currencies offered first when an account or a value is added. */
  others: string[]
  /** TFSA, FHSA and RRSP accounts with their contribution room. */
  canadian: boolean
}

const shared = globalThis as unknown as { financeHome?: Home }

/** Mirrors finance/household/settings.py `value`. */
export function homeFrom(settings: ReadonlyMap<string, string>): Home {
  const currency = settings.get("currency") ?? "CAD"
  const canadian = settings.get("canadian_accounts")
  return { currency, others: (settings.get("currencies") ?? "").split(",").filter((c) => c && c !== currency), canadian: canadian ? canadian === "on" : currency === "CAD" }
}

export function setHome(home: Home | undefined): void {
  shared.financeHome = home
}

export function home(): Home {
  return shared.financeHome ?? homeFrom(new Map())
}

export const homeCurrency = () => home().currency

/** " USD" after an amount in another currency than the main one, whose sign alone ("$") could mislead. */
export const otherCode = (currency: string | null) => (!currency || currency === homeCurrency() ? "" : ` ${currency}`)

/** Choices for a currency field: the household's own first, then `also`, such as the one it is in now. */
export function currencyOptions(...also: (string | null | undefined)[]): [string, string][] {
  const { currency, others } = home()
  return [...new Set([currency, ...others, ...also.filter((c): c is string => Boolean(c))])].map((c) => [c, currencyName(c)])
}

/** "Chequing" is how Canada writes it. */
export const spelled = (label: string) => (home().canadian ? label : label.replace("Chequing", "Checking"))

const CANADIAN_PLANS = new Set(["TFSA", "FHSA", "RRSP", "GROUP_RRSP"])

/** The kinds of account to offer: without Canadian accounts there are no registered ones, so no "non-registered" either. `current` always stays. */
export function planChoices<T extends readonly (readonly [string, string])[]>(choices: T, current?: string | null): [string, string][] {
  const { canadian } = home()
  return choices.filter(([plan]) => canadian || plan === current || !CANADIAN_PLANS.has(plan))
    .map(([plan, label]) => [plan, canadian ? label : spelled(label.replace("Non-registered investments", "Investments"))])
}
