/** When Gmail is read, in the person's own words. Mirrors `due` in finance/mail/google_mail.py. */
export const MAIL_RUN_HOUR = 6

export type MailSchedule = { last: string | null; next: string }

function zoneOrDefault(timeZone?: string | null): string {
  try {
    const zone = timeZone || "UTC"
    new Intl.DateTimeFormat("en-CA", { timeZone: zone })
    return zone
  } catch {
    return "UTC"
  }
}

/** "today at 6:00 a.m.", "yesterday at …" or "Dec 3 at …". */
export function dayAndTime(iso: string, timeZone?: string | null, now = new Date()): string {
  const zone = zoneOrDefault(timeZone)
  const day = (at: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(at)
  const at = new Date(iso)
  const yesterday = new Date(Date.parse(`${day(now)}T12:00:00Z`) - 86_400_000).toISOString().slice(0, 10)
  const name = day(at) === day(now) ? "today" : day(at) === yesterday ? "yesterday"
    : new Intl.DateTimeFormat("en-CA", { timeZone: zone, month: "short", day: "numeric", ...(day(at).slice(0, 4) === day(now).slice(0, 4) ? {} : { year: "numeric" }) }).format(at)
  return `${name} at ${new Intl.DateTimeFormat("en-CA", { timeZone: zone, hour: "numeric", minute: "2-digit" }).format(at)}`
}

export function mailSchedule(lastRunAt: string | null, requested: boolean, timeZone?: string | null, now = new Date()): MailSchedule {
  const zone = zoneOrDefault(timeZone)
  const day = (at: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(at)
  const today = day(now)
  const last = lastRunAt ? dayAndTime(lastRunAt, zone, now) : null
  const hour = Number(new Intl.DateTimeFormat("en-CA", { timeZone: zone, hour: "numeric", hourCycle: "h23" }).format(now))
  const readToday = lastRunAt !== null && day(new Date(lastRunAt)) === today
  // The job checks every minute, so a read that is asked for or overdue starts right away.
  const next = requested || (!readToday && hour >= MAIL_RUN_HOUR) ? "within a minute"
    : `${readToday ? "tomorrow" : "today"} at ${MAIL_RUN_HOUR}:00 a.m.`
  return { last, next }
}
