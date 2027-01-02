"use client"

import { useActionState, useEffect, useState } from "react"
import { CircleCheck, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { applyOverride, renameTransaction, type OverrideState, type RenameState, type Scope } from "@/app/transactions/[id]/actions"
import { useCategories } from "@/components/finance/category-marks"
import { NOT_SPENDING_LABELS, type Categories } from "@/lib/finance/categories"

const KINDS = ["spending", "card_settlement", "internal_transfer", "income", "asset_acquisition", "asset_disposal", "not_real"] as const
const kindLabel = (kind: string) => (kind === "spending" ? "Spending" : (NOT_SPENDING_LABELS[kind] ?? kind))

const field =
  "h-9 w-full min-w-0 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none dark:bg-input/30 focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"

function describeRule(rule: Record<string, string>, categories: Categories): string {
  const match = rule.merchant ? `merchant “${rule.merchant}”` : `pattern /${rule.pattern}/`
  const target = rule.kind && rule.kind !== "spending" ? kindLabel(rule.kind) : categories.name(rule.category)
  return `${match}${rule.account ? ` on ${rule.account}` : ""} → ${target}`
}

type Mode = "recategorize" | "rename"

/** Edit a transaction: recategorize (type and category) or rename, applied to it, its merchant's rows, or the merchant from now on. */
export function EditTransactionForm(props: {
  id: string
  kind: string
  category: string | null
  name: string
  statementText: string
  merchant?: { key: string; count: number }
  /** What "Apply to" starts on. */
  scope?: Scope
  onDone?: () => void
}) {
  const [mode, setMode] = useState<Mode>("recategorize")
  return (
    <div className="flex flex-col gap-4">
      <div role="radiogroup" aria-label="What to change" className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1">
        {(["recategorize", "rename"] as const).map((m) => (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={mode === m}
            onClick={() => setMode(m)}
            className="min-h-9 rounded-md text-sm font-medium text-muted-foreground transition-colors aria-checked:bg-background aria-checked:text-foreground aria-checked:shadow-sm focus-visible:outline-2 focus-visible:outline-ring"
          >
            {m === "recategorize" ? "Recategorize" : "Rename"}
          </button>
        ))}
      </div>
      {mode === "recategorize" ? <OverrideForm {...props} /> : <RenameForm {...props} />}
    </div>
  )
}

function ScopeChoice({ scope, setScope, merchant, future }: { scope: string; setScope: (s: string) => void; merchant?: { key: string; count: number }; future: string }) {
  return (
    <fieldset className="flex flex-col gap-2 text-sm">
      <legend className="mb-1 text-xs text-muted-foreground">Apply to</legend>
      <label className="flex items-center gap-2">
        <input type="radio" name="scope" value="transaction" checked={scope === "transaction"} onChange={() => setScope("transaction")} />
        This transaction only
      </label>
      {merchant && merchant.count > 1 ? (
        <label className="flex items-center gap-2">
          <input type="radio" name="scope" value="merchant" checked={scope === "merchant"} onChange={() => setScope("merchant")} />
          <span>All {merchant.count} transactions from <span className="font-mono text-xs">{merchant.key}</span></span>
        </label>
      ) : null}
      {merchant ? (
        <label className="flex items-center gap-2">
          <input type="radio" name="scope" value="merchant_rule" checked={scope === "merchant_rule"} onChange={() => setScope("merchant_rule")} />
          {merchant.count > 1 ? `All ${merchant.count}` : "This one"}, {future}
        </label>
      ) : null}
    </fieldset>
  )
}

function RenameForm({ id, name, statementText, merchant, onDone }: { id: string; name: string; statementText: string; merchant?: { key: string; count: number }; onDone?: () => void }) {
  const [state, action, pending] = useActionState<RenameState, FormData>(renameTransaction, {})
  useEffect(() => {
    if (state.message) onDone?.()
  }, [state, onDone])
  const [scope, setScope] = useState("transaction")
  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="id" value={id} />
      <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
        Name
        <Input name="name" defaultValue={name === statementText ? "" : name} placeholder={statementText} maxLength={120} />
        <span>Statement text: <span className="font-mono">{statementText}</span>. Leave the name empty to remove the one you gave.</span>
      </label>
      <ScopeChoice scope={scope} setScope={setScope} merchant={merchant} future="and name the merchant so future imports get it too" />
      <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
        Reason (kept in the history)
        <Input name="reason" placeholder="Renamed" maxLength={300} />
      </label>
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save name"}</Button>
        {state.message ? <span className="flex items-center gap-1.5 text-sm text-success"><CircleCheck className="size-4" aria-hidden />{state.message}</span> : null}
      </div>
      {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
    </form>
  )
}

function OverrideForm({
  id,
  kind,
  category,
  merchant,
  scope: initialScope = "transaction",
  onDone,
}: {
  id: string
  kind: string
  category: string | null
  merchant?: { key: string; count: number }
  scope?: Scope
  onDone?: () => void
}) {
  const [state, action, pending] = useActionState<OverrideState, FormData>(applyOverride, { step: "edit" })
  useEffect(() => {
    if (state.step === "done") onDone?.()
  }, [state, onDone])
  const [nextKind, setNextKind] = useState(kind)
  const categories = useCategories()
  const [scope, setScope] = useState<string>(initialScope)

  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="id" value={id} />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
          Type
          <select name="kind" defaultValue={kind} onChange={(e) => setNextKind(e.target.value)} className={field}>
            {KINDS.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
          Category
          <select name="category" defaultValue={category ?? ""} className={field} disabled={nextKind !== "spending"}>
            <option value="">Needs review (none)</option>
            {categories.list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
      </div>

      <ScopeChoice scope={scope} setScope={setScope} merchant={merchant} future="and save a rule so future imports follow it" />

      <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
        Reason (kept in the history)
        <Input name="reason" placeholder="Manual override" maxLength={300} />
      </label>

      {state.step === "decide" ? (
        <div className="rounded-md border border-warning/40 bg-warning-soft/40 p-3 text-sm">
          <p className="flex items-start gap-2 font-medium">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            {state.conflicts.length === 1 ? "An existing rule already" : `${state.conflicts.length} existing rules already`} match{state.conflicts.length === 1 ? "es" : ""} {state.merchantKey}
          </p>
          <ol className="mt-2 list-inside list-decimal space-y-1 text-xs text-muted-foreground">
            {state.conflicts.map((c) => (
              <li key={c.index}>
                <span className="font-mono">#{c.index + 1}</span> {describeRule(c.rule, categories)}
              </li>
            ))}
          </ol>
          <p className="mt-2 text-xs text-muted-foreground">The first matching rule wins. What should happen to the new rule?</p>
          <input type="hidden" name="ruleSha" value={state.sha256} />
          <div className="mt-3 flex flex-wrap gap-2">
            {state.conflicts.filter((c) => c.replaceable).length === 1 ? (
              <Button type="submit" name="ruleMode" value="replace" size="sm" disabled={pending}>Replace it</Button>
            ) : null}
            <Button type="submit" name="ruleMode" value="first" size="sm" variant={state.conflicts.some((c) => c.replaceable) ? "outline" : "default"} disabled={pending}>
              Put mine first
            </Button>
            <Button type="submit" name="ruleMode" value="skip" size="sm" variant="ghost" disabled={pending}>Don&apos;t save a rule</Button>
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save category"}</Button>
          {state.step === "done" ? (
            <span className="flex items-center gap-1.5 text-sm text-success"><CircleCheck className="size-4" aria-hidden />{state.message}</span>
          ) : null}
        </div>
      )}
      {"error" in state && state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
    </form>
  )
}
