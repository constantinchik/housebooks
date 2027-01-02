import { currencyName } from "./currencies"

/**
 * The money a person sees totals in, and what the admin chose for the household (Admin → Household). Code anywhere can ask for it.
 * People can choose differently, so on the server it belongs to the request: withLedger sets it on every read. In the browser
 * HouseholdMoney sets it, once for the person looking.
 */
export type Home = {
  /** What totals are shown in: the person's own choice, else the household's main currency. */
  currency: string
  /** Other currencies offered first when an account or a value is added. */
  others: string[]
  /** TFSA, FHSA and RRSP accounts with their contribution room. */
  canadian: boolean
}

const shared = globalThis as unknown as { financeHome?: Home; /** The request being answered (set in ledger.ts, on the server only). */ financeRequest?: () => object | undefined; financeHomes?: WeakMap<object, Home> }

/** Mirrors finance/household/settings.py `value`. */
export function homeFrom(settings: ReadonlyMap<string, string>, own?: string): Home {
  const main = settings.get("currency") ?? "CAD", currency = own ?? main
  const canadian = settings.get("canadian_accounts")
  return { currency, others: [main, ...(settings.get("currencies") ?? "").split(",")].filter((c) => c && c !== currency), canadian: canadian ? canadian === "on" : main === "CAD" }
}

export function setHome(home: Home | undefined): void {
  const request = shared.financeRequest?.()
  if (request && home) (shared.financeHomes ??= new WeakMap()).set(request, home)
  else shared.financeHome = home
}

export function home(): Home {
  const request = shared.financeRequest?.()
  return (request ? shared.financeHomes?.get(request) : shared.financeHome) ?? homeFrom(new Map())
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
