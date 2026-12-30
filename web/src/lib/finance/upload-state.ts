import type { Upload } from "./household"

/** Where an upload stands: it needs an answer, it can be imported, it is being worked on, or it is finished. */
export type UploadStage = "you" | "ready" | "working" | "done" | "dismissed"

export function uploadStage(u: Pick<Upload, "status" | "job">, questions: number): UploadStage {
  if (u.status === "dismissed") return "dismissed"
  if (u.status === "imported") return questions ? "you" : "done"
  if (u.job) return "working"
  return u.status === "ready" && !questions ? "ready" : "you"
}

const ORDER: UploadStage[] = ["you", "ready", "working", "done", "dismissed"]

/** What needs the person first, then what can be imported, then what is running; newest first within each. */
export function byStage<T extends { id: number; stage: UploadStage }>(a: T, b: T): number {
  return ORDER.indexOf(a.stage) - ORDER.indexOf(b.stage) || b.id - a.id
}

/** Finished uploads by the period they cover, latest first; one without a period counts from its upload day. */
export function byPeriod(a: Pick<Upload, "id" | "start" | "end" | "createdAt">, b: Pick<Upload, "id" | "start" | "end" | "createdAt">): number {
  const end = (u: typeof a) => u.end ?? u.createdAt.slice(0, 10)
  return end(b).localeCompare(end(a)) || (b.start ?? "").localeCompare(a.start ?? "") || b.id - a.id
}

export function stageSummary(stages: UploadStage[]): string {
  const n = (s: UploadStage) => stages.filter((x) => x === s).length
  return [n("you") && `${n("you")} need${n("you") === 1 ? "s" : ""} you`, n("ready") && `${n("ready")} ready to import`, n("working") && `${n("working")} in progress`].filter(Boolean).join(" · ")
}

/** "CIBC chequing ending 4567", from what the file itself says. */
export function foundLabel(found: Upload["found"]): string | null {
  if (!found?.bank && !found?.name) return null
  const name = found.name && found.bank && found.name.toLowerCase().includes(found.bank.toLowerCase()) ? found.name : [found.bank, found.name].filter(Boolean).join(" ")
  return found.endings?.[0] ? `${name} ending ${found.endings[0]}` : name
}

const day = (d: string, year = true) => new Date(`${d}T12:00:00`).toLocaleDateString("en-CA", { month: "short", day: "numeric", ...(year ? { year: "numeric" } : {}) })

/** "Dec 1 – 31, 2029" style period, with the year said once when it is the same. */
export function periodText(start?: string | null, end?: string | null): string | null {
  if (!start || !end) return null
  return `${day(start, start.slice(0, 4) !== end.slice(0, 4))} – ${day(end)}`
}
