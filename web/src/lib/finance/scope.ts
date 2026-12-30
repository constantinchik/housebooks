import type { Db } from "./ledger"

/**
 * The only way pages decide whose data they read (spec: People and family access).
 * A viewer maps from their sign-in (Authentik's `sub`, or "login:<person id>" with a password) to a person; they see their own accounts plus
 * accounts of people who granted them access. An unknown `sub` sees nothing.
 * With auth explicitly off (local dev only) the viewer is the first person.
 */

export type Viewer = { subject?: string; authOff?: boolean }
export type Person = { id: string; name: string; level: "self" | "view" | "edit" }
export type Scope = {
  viewer: Person | null
  /** People whose data this page shows (one, or all visible for "household"). */
  people: Person[]
  /** Account ids owned (at least partly) by `people`, with each person's share in basis points. */
  shares: Map<string, number>
  canEdit: boolean
}

export const EMPTY_SCOPE: Scope = { viewer: null, people: [], shares: new Map(), canEdit: false }

export async function viewerPerson(db: Db, viewer: Viewer): Promise<Person | null> {
  const row = viewer.authOff
    ? ((await db.prepare("SELECT id, display_name FROM people ORDER BY id LIMIT 1").get()) as { id: string; display_name: string } | undefined)
    : viewer.subject
      ? ((await db.prepare(viewer.subject.startsWith("login:")
          ? "SELECT id, display_name FROM people WHERE 'login:' || id = ?" : "SELECT id, display_name FROM people WHERE authentik_sub = ?").get(viewer.subject)) as { id: string; display_name: string } | undefined)
      : undefined
  return row ? { id: row.id, name: row.display_name, level: "self" } : null
}

export async function visiblePeople(db: Db, self: Person): Promise<Person[]> {
  const granted = (await db
    .prepare(
      `SELECT p.id, p.display_name, g.level FROM access_grants g JOIN people p ON p.id = g.subject_id
       WHERE g.viewer_id = ? ORDER BY p.id`,
    )
    .all(self.id)) as { id: string; display_name: string; level: "view" | "edit" }[]
  return [self, ...granted.map((g) => ({ id: g.id, name: g.display_name, level: g.level }))]
}

/** who: "me" (default), "household", or a person id the viewer may see. */
export async function scopeFor(db: Db, viewer: Viewer, who: string = "me"): Promise<Scope> {
  const self = (await viewerPerson(db, viewer))
  if (!self) return EMPTY_SCOPE
  const visible = (await visiblePeople(db, self))
  const people = who === "household" ? visible : who === "me" ? [self] : visible.filter((p) => p.id === who)
  if (!people.length) return { ...EMPTY_SCOPE, viewer: self }
  const marks = people.map(() => "?").join(",")
  const rows = (await db
    .prepare(`SELECT account_id, SUM(share_bp) AS share FROM account_owners WHERE person_id IN (${marks}) GROUP BY account_id`)
    .all(...people.map((p) => p.id))) as { account_id: string; share: number }[]
  const canEdit = people.length === 1 && (people[0].level === "self" || people[0].level === "edit")
  return { viewer: self, people, shares: new Map(rows.map((r) => [r.account_id, Math.min(r.share, 10000)])), canEdit }
}

/** Throws unless the viewer may edit this person's data (server actions call this). */
export async function assertCanEdit(db: Db, viewer: Viewer, personId: string): Promise<void> {
  const self = (await viewerPerson(db, viewer))
  if (!self) throw new Error("Not authorized")
  if (self.id === personId) return
  const grant = (await visiblePeople(db, self)).find((p) => p.id === personId)
  if (grant?.level !== "edit") throw new Error("Not authorized")
}
