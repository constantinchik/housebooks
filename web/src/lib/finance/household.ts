import "server-only"
import { cache } from "react"
import { backupWarning, readBackupStatus } from "./backups"
import { homeCurrency } from "./home"
import { withLedger, type Db } from "./ledger"
import { displayName, merchantNames } from "./names"
import { currentViewer } from "./session"
import { householdZone } from "./zone"

/** People, sharing, uploads and connections (docs/household.md-8). The database decides what each viewer gets. */

export type SignInState = "member" | "paused" | "waiting" | "dismissed" | "new"
export type Member = { id: string; name: string }
export type AdminPerson = Member & {
  username: string | null; linked: boolean; admin: boolean; active: boolean; aiParsing: boolean; gmailImport: boolean; gmailStatus: "connected" | "expired" | null
  /** Their name for the password sign-in, once they chose a password. */
  loginName: string | null
}
/** An invite nobody used yet. */
export type Invite = { id: string; name: string; expiresAt: string; expired: boolean }
export type JoinRequest = { subject: string; username: string | null; name: string; askedAt: string }
export type ShareLevel = "view" | "edit" | null
export type Sharing = { others: (Member & { level: ShareLevel })[]; sharedWithMe: (Member & { level: "view" | "edit" })[] }
export type Connection = { email: string; status: "connected" | "expired"; running: boolean; lastRunAt: string | null; result: Record<string, number | string> | null; timeZone: string | null }

/** What the signed-in person is and may use; read once per request. */
export type Me = { state: SignInState; admin: boolean; aiParsing: boolean; gmailImport: boolean; waiting: number; gmailStatus: Connection["status"] | null; gmailWarning: string | null; statements: number
  /** For the admin: why the ledger isn't safely backed up. */
  backupWarning: string | null }

export const readMe = cache(async (): Promise<Me> => {
  const viewer = await currentViewer()
  const me = await withLedger(async (db) => {
    const state = viewer.authOff ? "member" : (String((await db.prepare("SELECT finance_sign_in_state() AS s").get())?.s) as SignInState)
    const row = await db.prepare("SELECT ai_parsing, gmail_import, finance_is_admin() AS admin FROM people WHERE id = finance_viewer()").get()
    const admin = Boolean(row?.admin)
    const waiting = admin ? Number((await db.prepare("SELECT COUNT(*) AS n FROM join_requests WHERE state = 'waiting'").get())?.n) : 0
    const connection = await db.prepare("SELECT status FROM google_connections WHERE person_id = finance_viewer()").get()
    const gmailStatus = (connection?.status as Me["gmailStatus"]) ?? null
    const gmailImport = Number(row?.gmail_import) === 1
    const gmailWarning = gmailImport && gmailStatus !== "connected" ? (gmailStatus === "expired" ? "Reconnect Gmail" : "Connect Gmail") : null
    // Statements that need the person: anything that isn't being worked on, or questions left after import.
    const statements = Number((await db.prepare(
      `SELECT COUNT(*) AS n FROM statement_uploads u WHERE u.person_id = finance_viewer() AND ((u.status NOT IN ('imported', 'dismissed') AND u.job IS NULL)
        OR (u.status = 'imported' AND (EXISTS (SELECT 1 FROM upload_questions q WHERE q.upload_id = u.id AND q.status = 'open') OR (u.job IS NULL AND u.detail_json::json -> 'fix' ->> 'state' IN ('asks', 'proposed')))))`,
    ).get())?.n)
    return { statements, state, admin, aiParsing: Number(row?.ai_parsing) === 1, gmailImport, waiting, gmailStatus, gmailWarning }
  }, undefined, viewer)
  return { ...me, backupWarning: me.admin ? backupWarning(await readBackupStatus()) : null }
})

/** Whether Sign out also ends the Authentik session (Admin → Server). */
export async function readAuthentikSignOut(db: Db): Promise<boolean> {
  return (await db.prepare("SELECT value FROM household_settings WHERE key = 'authentik_sign_out'").get())?.value === "on"
}

export async function readAdminPeople(db: Db): Promise<AdminPerson[]> {
  return (await db.prepare("SELECT * FROM finance_admin_people()").all()).map((r) => ({
    id: String(r.id), name: String(r.display_name), username: r.username ? String(r.username) : null, linked: Boolean(r.linked), admin: r.is_admin === 1,
    active: r.active === 1, aiParsing: r.ai_parsing === 1, gmailImport: r.gmail_import === 1, gmailStatus: (r.gmail_status as AdminPerson["gmailStatus"]) ?? null,
    loginName: r.login_username ? String(r.login_username) : null,
  }))
}

export async function readInvites(db: Db): Promise<Invite[]> {
  return (await db.prepare("SELECT code_sha256, display_name, expires_at, expires_at <= extract(epoch FROM now()) AS expired FROM login_links WHERE display_name IS NOT NULL ORDER BY created_at").all()).map((r) => ({
    id: String(r.code_sha256), name: String(r.display_name), expiresAt: new Date(Number(r.expires_at) * 1000).toISOString(), expired: Boolean(r.expired),
  }))
}

export async function readJoinRequests(db: Db, state: "waiting" | "dismissed"): Promise<JoinRequest[]> {
  return (await db.prepare("SELECT * FROM join_requests WHERE state = ? ORDER BY created_at").all(state)).map((r) => ({
    subject: String(r.subject), username: r.username ? String(r.username) : null, name: String(r.display_name), askedAt: String(r.created_at),
  }))
}

export async function readSharing(db: Db): Promise<Sharing> {
  const people = (await db.prepare("SELECT d.id, d.display_name, d.id = finance_viewer() AS me FROM finance_directory() d").all())
  const grants = (await db.prepare("SELECT viewer_id, subject_id, level FROM access_grants WHERE subject_id = finance_viewer() OR viewer_id = finance_viewer()").all())
  const others = people.filter((p) => !p.me).map((p) => ({ id: String(p.id), name: String(p.display_name) }))
  const level = (id: string, side: "viewer_id" | "subject_id") => (grants.find((g) => g[side] === id)?.level as "view" | "edit" | undefined) ?? null
  return {
    others: others.map((p) => ({ ...p, level: level(p.id, "viewer_id") })),
    sharedWithMe: others.flatMap((p) => { const l = level(p.id, "subject_id"); return l ? [{ ...p, level: l }] : [] }),
  }
}

/** Whether the admin has finished the Google setup. */
export async function googleReady(db: Db): Promise<boolean> {
  return Boolean((await db.prepare("SELECT finance_google_ready() AS ready").get())?.ready)
}

export async function readConnection(db: Db): Promise<Connection | null> {
  const r = await db.prepare("SELECT * FROM google_connections WHERE person_id = finance_viewer()").get()
  const zone = r ? await db.prepare("SELECT value FROM person_settings WHERE person_id = ? AND key = 'timezone'").get(String(r.person_id)) : undefined
  const timeZone = zone ? String(zone.value) : householdZone()
  return r ? { timeZone, email: String(r.email), status: r.status as Connection["status"], running: r.run_requested === 1, lastRunAt: r.last_run_at ? String(r.last_run_at) : null,
    result: r.last_result_json ? JSON.parse(String(r.last_result_json)) : null } : null
}

// ------------------------------------------------------------------ uploaded statements

export type UploadStatus = "ready" | "needs_account" | "needs_columns" | "unreadable" | "problem" | "imported" | "dismissed"
export type UploadPreviewRow = { date: string; /** The statement text. */ description: string; /** What to show for it. */ name: string; amount_minor: number; kind: string; category: string | null; new: boolean; by: "rule" | "seen" | "jev" | "ai" | "you" | null }
export type UploadStep = { key: "read" | "account" | "check" | "categorize" | "questions"; state: "running" | "waiting" | "done" | "failed" | "skipped"; detail: string; at: string }
export type UploadQuestion = {
  id: number; uploadId: number; question: string; description: string; date: string; count: number; totalMinor: number; currency: string; personal: boolean; options: string[]
}
export type CsvColumns = { has_header: boolean; date: number | null; date_format: string; description: number | null; amount: number | null; out: number | null; in: number | null; balance: number | null; positive: "in" | "out" }
export type Upload = {
  id: number; accountId: string | null; /** Of its amounts. */ currency: string; filename: string; media: "pdf" | "csv"; status: UploadStatus; reason: string | null; createdAt: string; /** The day it was added, where the household lives. */ uploadedOn: string; updatedAt: string; aiOn: boolean
  /** Being worked on in the background, and every step so far (finance/statements/pipeline.py). */
  job: "queued" | "running" | null; steps: UploadStep[]; ai_can?: boolean
  start?: string; end?: string; new?: number; existing?: number; lookalikes?: number
  opening_minor?: number | null; closing_minor?: number | null; with_upload?: number | null; ai?: boolean; coins?: number
  /** What the AI needs to know to read it (answered with /uploads/tell). */
  ask?: { question: string; options: string[] }
  sample?: string[][]; guess?: CsvColumns; added?: number
  /** What the file says about its account, how the account was found, and what to offer when it wasn't (finance/statements/identify.py). */
  found?: { bank?: string | null; name?: string | null; endings?: string[]; currency?: string }; matched?: string; likely?: string[]; suggested?: NewAccount | null
  /** What the person said is wrong with the import, and what the AI did or asks about it (finance/statements/corrections.py). */
  fix?: UploadFix
  /** What it became, once imported. */
  statements: { id: number; period: string }[]
}
export type FixRow = { id: string; date: string; description: string; amount_minor: number; why?: string }
export type UploadFix = {
  state: "queued" | "asks" | "proposed" | "done" | "undone" | "failed"; said: string[]; reply?: string; question?: string; options?: string[]; applied?: boolean
  changes?: { ids: string[]; shown?: string; count?: number; kind?: string; category?: string | null; name?: string; rule?: unknown; removed?: boolean; added?: boolean }[]
  remove?: FixRow[]; add?: { date: string; description: string; debit: number; credit: number }[]
}
export type NewAccount = { name: string; institution: string; plan: string; type?: string | null; currency?: string | null }

const MAY_EDIT = "(SELECT finance_viewer() UNION SELECT subject_id FROM access_grants WHERE viewer_id = finance_viewer() AND level = 'edit')"

const currentDayOf = (at: string) => new Intl.DateTimeFormat("en-CA", { timeZone: householdZone() || undefined, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(at))

/** Uploads the viewer may work on, newest first, with up to `imported` finished ones. Their rows are read on demand (readUploadRows). */
export async function readUploads(db: Db, imported = 1000): Promise<Upload[]> {
  const rows = await db.prepare(
    `SELECT u.*, COALESCE((SELECT ai_parsing FROM people WHERE id = u.person_id), 0) AS ai_on, (SELECT currency FROM accounts WHERE id = u.account_id) AS currency FROM statement_uploads u
     WHERE (CASE WHEN u.account_id IS NULL THEN u.person_id IN ${MAY_EDIT} ELSE u.account_id IN (SELECT account_id FROM account_owners WHERE person_id IN ${MAY_EDIT}) END)
       AND (u.status <> 'imported' OR u.id IN (SELECT id FROM statement_uploads WHERE status = 'imported' ORDER BY updated_at DESC, id DESC LIMIT ?)
         OR EXISTS (SELECT 1 FROM upload_questions q WHERE q.upload_id = u.id AND q.status = 'open'))
     ORDER BY u.id DESC`,
  ).all(imported)
  const parsed = rows.map((r) => ({ r, detail: JSON.parse(String(r.detail_json)) as Partial<Upload> & { rows?: unknown; more?: unknown; proposal?: unknown; suggestions?: unknown; source_ids?: number[] } }))
  const sources = [...new Set(parsed.flatMap((p) => p.detail.source_ids ?? []))]
  const periods = sources.length ? await db.prepare(`SELECT id, account_id, period FROM sources WHERE id IN (${sources.map(() => "?").join(",")}) ORDER BY period DESC`).all(...sources) : []
  return parsed.map(({ r, detail: { rows: _rows, more: _more, proposal: _proposal, suggestions: _suggestions, source_ids: ids = [], ...detail } }) => ({
    ...detail, id: Number(r.id), accountId: r.account_id ? String(r.account_id) : null, filename: String(r.filename), media: r.media as Upload["media"],
    currency: String(r.currency ?? detail.found?.currency ?? homeCurrency()), status: r.status as UploadStatus, reason: r.reason ? String(r.reason) : null, createdAt: String(r.created_at), uploadedOn: currentDayOf(String(r.created_at)), updatedAt: String(r.updated_at), aiOn: r.ai_on === 1,
    job: (r.job as Upload["job"]) ?? null, steps: JSON.parse(String(r.steps_json)) as UploadStep[],
    statements: periods.filter((p) => ids.includes(Number(p.id)) && p.account_id === r.account_id).map((p) => ({ id: Number(p.id), period: String(p.period) })),
  }))
}

/** What was read from one upload, row by row. */
export async function readUploadRows(db: Db, id: number): Promise<{ rows: UploadPreviewRow[]; more: number }> {
  const r = await db.prepare("SELECT detail_json FROM statement_uploads WHERE id = ?").get(id)
  const detail = r ? (JSON.parse(String(r.detail_json)) as { rows?: UploadPreviewRow[]; more?: number }) : {}
  const merchants = await merchantNames(db)
  return { rows: (detail.rows ?? []).map((row) => ({ ...row, name: displayName(row.description, null, merchants).name })), more: detail.more ?? 0 }
}

/** The uploaded file itself, for the person to look at. */
export async function readUploadFile(db: Db, id: number): Promise<{ path: string; sha256: string; filename: string } | null> {
  const r = await db.prepare("SELECT path, sha256, filename FROM statement_uploads WHERE id = ?").get(id)
  return r ? { path: String(r.path), sha256: String(r.sha256), filename: String(r.filename) } : null
}

/** Open questions in the accounts shown: of uploads in review, and of statements already imported. */
export async function readQuestions(db: Db): Promise<UploadQuestion[]> {
  const rows = await db.prepare(
    `SELECT q.id, q.upload_id, q.question, q.detail_json, a.currency FROM upload_questions q JOIN statement_uploads u ON u.id = q.upload_id LEFT JOIN accounts a ON a.id = u.account_id
     WHERE q.status = 'open' AND u.status IN ('ready', 'imported') ORDER BY q.id`,
  ).all()
  return rows.map((r) => {
    const d = JSON.parse(String(r.detail_json)) as { description: string; date: string; count: number; total_minor: number; personal: boolean; options: string[] }
    return { id: Number(r.id), uploadId: Number(r.upload_id), question: String(r.question), description: d.description, date: d.date, count: d.count,
      totalMinor: d.total_minor, currency: String(r.currency ?? homeCurrency()), personal: d.personal, options: d.options }
  })
}

/** Accounts the viewer may add statements to: their own, and those of people who let them edit. */
export async function editableAccountIds(db: Db): Promise<Set<string>> {
  return new Set((await db.prepare(`SELECT DISTINCT account_id FROM account_owners WHERE person_id IN ${MAY_EDIT}`).all()).map((r) => String(r.account_id)))
}

// ------------------------------------------------------------------ first steps

export type Setup = { accounts: number; data: boolean; target: boolean }

/** What a new person has done so far (their own rows). */
export async function readSetup(db: Db): Promise<Setup> {
  const row = await db.prepare(
    `SELECT (SELECT COUNT(*) FROM account_owners WHERE person_id = finance_viewer()) AS accounts,
       EXISTS (SELECT 1 FROM transactions) OR EXISTS (SELECT 1 FROM account_balances) OR EXISTS (SELECT 1 FROM value_snapshots) AS data,
       EXISTS (SELECT 1 FROM manual_values WHERE key = 'emergency_target' AND person_id = finance_viewer()) AS target`,
  ).get()
  return { accounts: Number(row?.accounts), data: Boolean(row?.data), target: Boolean(row?.target) }
}
