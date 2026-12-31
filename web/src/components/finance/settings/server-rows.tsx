import { CopyBox } from "@/components/finance/copy-box"

export type ServerRow = {
  name: string
  value: React.ReactNode
  /** What it does, in a sentence. */
  about: React.ReactNode
  /** How to change it on the server, in order. Without steps the row only informs. */
  steps?: { text: React.ReactNode; /** To copy; `label` as read after "Copy". */ line?: string; label?: string }[]
  /** What the row offers to do; "Change" unless given. */
  verb?: string
}

function Facts({ row }: { row: ServerRow }) {
  return (
    <span className="grid min-w-0 gap-x-3 gap-y-0.5 sm:grid-cols-[9rem_minmax(0,1fr)]">
      <span className="font-medium">{row.name}</span>
      <span className="min-w-0"><span className="block wrap-anywhere">{row.value}</span><span className="block text-muted-foreground">{row.about}</span></span>
    </span>
  )
}

/** How the app was started: each row says what it is, and opens to the steps that change it. */
export function ServerRows({ title, rows }: { title: string; rows: ServerRow[] }) {
  return (
    <section>
      <h4 className="mb-2 text-sm text-muted-foreground">{title}</h4>
      <ul className="divide-y rounded-lg border text-sm">
        {rows.map((row) => <li key={row.name}>{row.steps ? (
          <details className="group">
            <summary className="grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] gap-3 px-3 py-3"><Facts row={row} /><span className="text-link group-open:hidden">{row.verb ?? "Change"}</span></summary>
            <ol className="grid gap-3 px-3 pb-3 sm:pl-[10.5rem]">
              {row.steps.map((step, i) => (
                <li key={i} className="grid grid-cols-[minmax(0,1fr)] gap-1.5">
                  <span className="wrap-anywhere">{row.steps!.length > 1 ? `${i + 1}. ` : null}{step.text}</span>
                  {step.line ? <CopyBox value={step.line} label={step.label ?? "the command"} /> : null}
                </li>
              ))}
            </ol>
          </details>
        ) : <div className="px-3 py-3"><Facts row={row} /></div>}</li>)}
      </ul>
    </section>
  )
}
