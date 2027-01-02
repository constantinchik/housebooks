/** "2027-01-03" → "Jan 3". */
export function shortDate(day: string): string {
  const [year, month, date] = day.split("-").map(Number)
  return new Intl.DateTimeFormat("en-CA", { month: "short", day: "numeric", timeZone: "UTC" }).format(Date.UTC(year, month - 1, date))
}

/** The day ("YYYY-MM-DD") that many days later. */
export function addDays(day: string, days: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)
}
