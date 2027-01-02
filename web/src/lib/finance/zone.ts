/**
 * The household's time zone, for people without one of their own: the admin's choice (Admin → Household), else
 * FINANCE_TIMEZONE, else UTC. withLedger refreshes the choice on every read, so date code can ask for it anywhere.
 */
const shared = globalThis as unknown as { financeZone?: string }

export function setHouseholdZone(zone: string | undefined): void {
  shared.financeZone = zone
}

export function householdZone(): string {
  return shared.financeZone || process.env.FINANCE_TIMEZONE?.trim() || "UTC"
}
