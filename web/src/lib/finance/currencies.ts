/** Money the ledger can keep; the same list as finance/ledger/currencies.py (a test compares them). */
export const MONEY = ["AED", "AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "GEL", "HKD", "HUF", "ILS", "INR", "KZT", "MAD", "MDL", "MXN",
  "MYR", "NOK", "NZD", "PEN", "PHP", "PLN", "RON", "RSD", "SAR", "SEK", "SGD", "THB", "TRY", "TWD", "UAH", "USD", "ZAR"] as const

const names = new Intl.DisplayNames("en", { type: "currency" })

/** "EUR · Euro" */
export const currencyName = (code: string) => `${code} · ${names.of(code)}`

export const isCoin = (code: string) => code === "BTC" || code === "ETH"

const CANADA = /^America\/(Toronto|Vancouver|Edmonton|Winnipeg|Halifax|St_Johns|Regina|Montreal|Moncton|Whitehorse|Yellowknife|Iqaluit|Glace_Bay|Goose_Bay|Swift_Current|Dawson|Dawson_Creek|Fort_Nelson|Cambridge_Bay|Inuvik|Rankin_Inlet|Resolute|Creston|Atikokan|Blanc-Sablon)$/
const UNITED_STATES = /^(America\/(New_York|Chicago|Denver|Los_Angeles|Phoenix|Anchorage|Detroit|Boise|Juneau|Sitka|Nome|Adak|Metlakatla|Yakutat|Menominee|Puerto_Rico|Indiana\/.*|Kentucky\/.*|North_Dakota\/.*)|Pacific\/Honolulu|US\/.*)$/
const ZONES: Record<string, string> = {
  "Europe/London": "GBP", "Europe/Belfast": "GBP", "Europe/Jersey": "GBP", "Europe/Guernsey": "GBP", "Europe/Isle_of_Man": "GBP", "Europe/Zurich": "CHF", "Europe/Vaduz": "CHF",
  "Europe/Stockholm": "SEK", "Europe/Oslo": "NOK", "Arctic/Longyearbyen": "NOK", "Europe/Copenhagen": "DKK", "Europe/Warsaw": "PLN", "Europe/Prague": "CZK", "Europe/Budapest": "HUF",
  "Europe/Bucharest": "RON", "Europe/Belgrade": "RSD", "Europe/Chisinau": "MDL", "Europe/Kyiv": "UAH", "Europe/Kiev": "UAH", "Europe/Istanbul": "TRY",
  "Asia/Tbilisi": "GEL", "Asia/Almaty": "KZT", "Asia/Jerusalem": "ILS", "Asia/Dubai": "AED", "Asia/Riyadh": "SAR", "Asia/Kolkata": "INR", "Asia/Calcutta": "INR", "Asia/Singapore": "SGD",
  "Asia/Hong_Kong": "HKD", "Asia/Shanghai": "CNY", "Asia/Taipei": "TWD", "Asia/Bangkok": "THB", "Asia/Kuala_Lumpur": "MYR", "Asia/Manila": "PHP", "Asia/Nicosia": "EUR",
  "Africa/Johannesburg": "ZAR", "Africa/Casablanca": "MAD", "America/Mexico_City": "MXN", "America/Sao_Paulo": "BRL", "America/Lima": "PEN", "Pacific/Auckland": "NZD",
  "Atlantic/Canary": "EUR", "Atlantic/Madeira": "EUR", "Atlantic/Azores": "EUR",
}
/** In Europe, but neither the euro nor a currency the app keeps. */
const NO_GUESS = new Set(["Europe/Minsk", "Europe/Moscow", "Europe/Kaliningrad", "Europe/Samara", "Europe/Volgograd", "Europe/Saratov", "Europe/Ulyanovsk", "Europe/Astrakhan", "Europe/Kirov", "Europe/Simferopol", "Europe/Tirane", "Europe/Skopje", "Europe/Sarajevo"])

/** The currency people in a time zone most likely count in, to start the setup guide with; undefined when it says nothing. */
export function currencyOfZone(zone: string): string | undefined {
  if (ZONES[zone]) return ZONES[zone]
  if (CANADA.test(zone)) return "CAD"
  if (UNITED_STATES.test(zone)) return "USD"
  if (zone.startsWith("Australia/")) return "AUD"
  return zone.startsWith("Europe/") && !NO_GUESS.has(zone) ? "EUR" : undefined
}
