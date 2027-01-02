import type { GroupSummary } from "./groups"
import { dayLabel } from "./view"

/** Order and dates of the Groups table. */

export type GroupSortField = "date" | "amount" | "count" | "name"
export const DEFAULT_GROUP_SORT = "date-desc"

export function parseGroupSort(value: unknown): string {
  return typeof value === "string" && /^(date|amount|count|name)-(asc|desc)$/.test(value) ? value : DEFAULT_GROUP_SORT
}

type Dated = Pick<GroupSummary, "startDate" | "endDate" | "firstDate" | "lastDate">

/** The group's own dates, else those of its transactions. A trip booked months ahead can start after its last transaction. */
export function groupDates(group: Dated): { start?: string; end?: string } {
  const start = group.startDate ?? group.firstDate
  const end = group.endDate ?? group.lastDate
  if (!start || !end) return { start: start ?? end, end: end ?? start }
  if (start <= end) return { start, end }
  return group.startDate ? { start, end: start } : { start: end, end }
}

/** "Mar 4 – 12, 2030", saying the month and year once where both ends share them. */
export function dateRange(start: string, end: string): string {
  const year = (date: string) => date.slice(0, 4)
  if (start === end) return `${dayLabel(start)}, ${year(start)}`
  if (year(start) !== year(end)) return `${dayLabel(start)}, ${year(start)} – ${dayLabel(end)}, ${year(end)}`
  return `${dayLabel(start)} – ${start.slice(0, 7) === end.slice(0, 7) ? Number(end.slice(8)) : dayLabel(end)}, ${year(end)}`
}

export function dayCount(start: string, end: string): number {
  return Math.round((Date.parse(end) - Date.parse(start)) / 86_400_000) + 1
}

/** One number to order by: other currencies count at today's rate, so a trip paid in them ranks where it belongs. */
function sortTotal(group: GroupSummary, rates: Readonly<Record<string, number>>): number | undefined {
  const sums = Object.entries(group.spending)
  return sums.length ? sums.reduce((sum, [currency, cents]) => sum + cents * (rates[currency] ?? 1), 0) : undefined
}

/** Groups without the value (no dates, no spending) stay at the end in both directions. */
export function sortGroups(groups: readonly GroupSummary[], sort: string, rates: Readonly<Record<string, number>> = {}): GroupSummary[] {
  const [field, direction] = sort.split("-") as [GroupSortField, "asc" | "desc"]
  const valueOf = (group: GroupSummary) =>
    field === "name" ? group.name : field === "count" ? group.count : field === "amount" ? sortTotal(group, rates) : groupDates(group).start
  return groups.map((group) => ({ group, value: valueOf(group) })).sort((a, b) => {
    const name = a.group.name.localeCompare(b.group.name, "en", { numeric: true })
    if (a.value === undefined || b.value === undefined) return a.value === b.value ? name : a.value === undefined ? 1 : -1
    const order = field === "name" ? name : a.value < b.value ? -1 : a.value > b.value ? 1 : 0
    return (direction === "asc" ? order : -order) || name
  }).map(({ group }) => group)
}
