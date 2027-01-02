"use client"

import { Tip } from "@/components/finance/tip"
import { useActionState, useEffect, useRef, useState, useTransition } from "react"
import { useRouter } from "next/navigation"
import { ArrowDown, ArrowUp, PencilLine, Plus, Trash2, WandSparkles } from "lucide-react"
import { applyRules, moveRule, removeRule, saveRule, testRule, type RuleTest } from "@/app/settings/actions"
import { selectField } from "@/components/finance/action-dialogs"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { iconOnPhones } from "@/components/finance/page-heading"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useCategories } from "@/components/finance/category-marks"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import { formatCents } from "@/lib/finance/money"
import { containedText, ruleFrom, type RuleMode } from "@/lib/finance/rule-text"
import type { Rule } from "@/lib/finance/rules"
import { cn } from "@/lib/utils"
import { Field, Status } from "./form-bits"

export type RuleAccount = { id: string; name: string }
const KINDS = ["spending", "income", "internal_transfer", "card_settlement", "asset_acquisition", "asset_disposal", "not_real"] as const
const kindLabel = (kind: string) => (kind === "spending" ? "Spending" : NOT_SPENDING_LABELS[kind] ?? kind)
const MODES: [RuleMode, string][] = [["merchant", "Merchant is"], ["contains", "Description contains"], ["pattern", "Matches pattern (advanced)"]]

function ruleTitle(rule: Rule) {
  const text = rule.pattern ? containedText(rule.pattern) : undefined
  return rule.merchant ?? (text !== undefined ? <>contains &ldquo;{text}&rdquo;</> : <code className="text-xs">{rule.pattern}</code>)
}

/** Add a rule (no index) or edit one. "Check" shows what it would match before saving. */
function RuleDialog({ personId, sha256, accounts, rule, index, trigger, start = false, onClose }: { personId: string; sha256: string; accounts: RuleAccount[]; rule?: Rule; index?: number; trigger: React.ReactNode; /** Opens by itself. */ start?: boolean; onClose?: () => void }) {
  const [open, setShown] = useState(start)
  const setOpen = (next: boolean) => { setShown(next); if (!next) onClose?.() }
  const initialMode: RuleMode = !rule || rule.merchant ? "merchant" : containedText(rule.pattern ?? "") !== undefined ? "contains" : "pattern"
  const [mode, setMode] = useState<RuleMode>(initialMode)
  const [value, setValue] = useState(rule?.merchant ?? (initialMode === "contains" ? containedText(rule?.pattern ?? "") ?? "" : rule?.pattern ?? ""))
  const [kind, setKind] = useState(rule?.kind ?? "spending")
  const categories = useCategories()
  const [category, setCategory] = useState(rule?.category ?? "")
  const [account, setAccount] = useState(rule?.account ?? "")
  const [note, setNote] = useState(rule?.reason ?? "")
  const [found, setFound] = useState<RuleTest & { error?: string }>()
  const [testing, startTest] = useTransition()
  const current = () => ruleFrom({ mode, value, kind, category, account, note })
  const [state, action, pending] = useActionState(async () => {
    const result = await saveRule(personId, index ?? null, current(), sha256)
    if (result.ok) setOpen(false)
    return result
  }, {})
  const change = <T,>(set: (v: T) => void) => (v: T) => { set(v); setFound(undefined) }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader><DialogTitle>{rule ? "Edit rule" : "Add rule"}</DialogTitle><DialogDescription>Applies to transactions imported from now on. New rules go first, and the first match wins.</DialogDescription></DialogHeader>
        <form action={action} className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
          <Field id="ru-mode" label="When"><select id="ru-mode" className={selectField} value={mode} onChange={(e) => change(setMode)(e.target.value as RuleMode)}>{MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field id="ru-value" label={mode === "merchant" ? "Merchant" : mode === "contains" ? "Text" : "Pattern"}><Input id="ru-value" value={value} onChange={(e) => change(setValue)(e.target.value)} maxLength={160} required placeholder={mode === "pattern" ? "e.g. ^PRESTO" : "e.g. Corner Bakery"} /></Field>
          <Field id="ru-kind" label="Count it as"><select id="ru-kind" className={selectField} value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}</select></Field>
          {kind === "spending" ? <Field id="ru-category" label="Category"><select id="ru-category" className={selectField} value={category} required onChange={(e) => setCategory(e.target.value)}><option value="">Choose…</option>{categories.list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field> : null}
          <Field id="ru-account" label="In"><select id="ru-account" className={selectField} value={account} onChange={(e) => change(setAccount)(e.target.value)}><option value="">All my accounts</option>{accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field>
          <Field id="ru-note" label="Note (optional)"><Input id="ru-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} /></Field>
          <div className="rounded-lg border p-3 text-sm sm:col-span-2">
            <div className="flex items-center justify-between gap-3">
              <span className={found?.error ? "text-destructive" : ""} role="status">{testing ? "Checking…" : found?.error ?? (found ? `Matches ${found.count} transaction${found.count === 1 ? "" : "s"}${found.taken ? `, ${found.taken} already taken by a rule above` : ""}` : "See what this matches")}</span>
              <Button type="button" variant="outline" size="sm" disabled={!value.trim() || testing} onClick={() => startTest(async () => setFound(await testRule(personId, current(), index ?? null)))}>Check</Button>
            </div>
            {found?.examples.length ? <ul className="mt-2 divide-y">{found.examples.map((t, i) => <li key={i} className="flex justify-between gap-3 py-1 text-xs"><span className="min-w-0 wrap-anywhere">{t.date} · {t.description}</span><span className="shrink-0 font-mono tabular-nums">{formatCents(t.amount_minor, t.currency)}</span></li>)}</ul> : null}
          </div>
          <div className="sm:col-span-2"><Status state={state} saved="" /></div>
          <DialogFooter className="sm:col-span-2 sm:flex-row sm:justify-end"><Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit" disabled={pending}>{pending ? "Saving…" : rule ? "Save" : "Add rule"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function AddRule(props: { personId: string; sha256: string; accounts: RuleAccount[] }) {
  return <RuleDialog key={props.sha256} {...props} trigger={<Button size="sm" className={iconOnPhones}><Plus aria-hidden /><span className="max-sm:sr-only">Add rule</span></Button>} />
}

/** Runs the rules over what's already imported: first says how many would change. */
export function ApplyRules({ personId }: { personId: string }) {
  const [open, setOpen] = useState(false)
  const [state, setState] = useState<{ changes?: number; uncategorized?: number; examples?: { description: string; to: string }[]; error?: string; done?: boolean }>({})
  const [pending, start] = useTransition()
  const run = (apply: boolean) => start(async () => {
    const result = await applyRules(personId, apply)
    setState({ ...result, done: apply && !result.error })
  })
  return (
    <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (value) { setState({}); run(false) } }}>
      <DialogTrigger asChild><Button size="sm" variant="outline" className={iconOnPhones}><WandSparkles aria-hidden /><span className="max-sm:sr-only">Apply to past</span></Button></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Apply rules to past transactions</DialogTitle><DialogDescription>Categories you chose yourself stay as they are.</DialogDescription></DialogHeader>
        <div className="text-sm" role="status">
          {state.error ? <p className="text-destructive">{state.error}</p> : pending || state.changes === undefined ? "Checking…"
            : state.done ? `Done. ${state.changes} transaction${state.changes === 1 ? "" : "s"} updated.`
            : state.changes ? <>{state.changes} transaction{state.changes === 1 ? "" : "s"} would change:<ul className="mt-2 list-disc pl-5 text-muted-foreground">{state.examples?.map((e, i) => <li key={i} className="wrap-anywhere">{e.description} → {e.to === "spending" ? "Spending" : NOT_SPENDING_LABELS[e.to] ?? e.to}</li>)}{state.changes > (state.examples?.length ?? 0) ? <li>and {state.changes - (state.examples?.length ?? 0)} more</li> : null}</ul></>
            : "Everything already matches your rules."}
          {!pending && state.uncategorized ? <p className="mt-2 text-muted-foreground">{state.uncategorized} {state.uncategorized === 1 ? "transaction has" : "transactions have"} no category and no rule.</p> : null}
        </div>
        <DialogFooter className="sm:flex-row sm:justify-end"><Button variant="outline" onClick={() => setOpen(false)}>{state.changes && !state.done ? "Cancel" : "Close"}</Button>{state.changes && !state.done ? <Button disabled={pending} onClick={() => run(true)}>{pending ? "Applying…" : `Update ${state.changes}`}</Button> : null}</DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** `edit`: the rule a link asked for; it is in view with its dialog open, once. */
export function RulesList({ personId, rules, sha256, accounts, edit }: { personId: string; rules: Rule[]; sha256: string; accounts: RuleAccount[]; edit?: number }) {
  const router = useRouter()
  const asked = useRef<HTMLLIElement>(null)
  const [opened, setOpened] = useState(edit)
  useEffect(() => {
    // Only the page's own scroll area: scrollIntoView would also push the fixed frame around it.
    const row = asked.current
    let area = row?.parentElement
    while (area && !(/auto|scroll/.test(getComputedStyle(area).overflowY) && area.scrollHeight > area.clientHeight)) area = area.parentElement
    if (row && area) area.scrollTop += row.getBoundingClientRect().top - area.getBoundingClientRect().top - area.clientHeight / 2
  }, [])
  const [query, setQuery] = useState("")
  const [error, setError] = useState<string>()
  const [moving, startMove] = useTransition()
  const categories = useCategories()
  const names = new Map(accounts.map((a) => [a.id, a.name]))
  if (!rules.length) return <p className="rounded-lg border px-3 py-8 text-center text-sm text-muted-foreground">No rules yet. Add one here, or while editing a transaction choose &ldquo;all transactions from this merchant, now and later&rdquo;.</p>
  const needle = query.trim().toLowerCase()
  const shown = rules.map((rule, index) => ({ rule, index })).filter(({ rule }) => !needle || [rule.merchant, rule.pattern, containedText(rule.pattern ?? ""), rule.category && categories.name(rule.category), rule.reason, rule.kind && kindLabel(rule.kind)].some((t) => t?.toLowerCase().includes(needle)))
  const move = (index: number, to: number) => startMove(async () => setError((await moveRule(personId, index, to, sha256)).error))
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      {rules.length > 8 ? <Input type="search" aria-label="Search rules" placeholder="Search rules" value={query} onChange={(e) => setQuery(e.target.value)} /> : null}
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
      <ol className="divide-y rounded-lg border">
        {shown.map(({ rule, index }) => {
          const label = rule.merchant ?? rule.pattern ?? "this rule"
          return (
            <li key={`${index}:${label}`} ref={index === edit ? asked : undefined} className={cn("flex items-center justify-between gap-2 px-3 py-2 text-sm", index === edit && "bg-primary-soft")}>
              <div className="min-w-0">
                <div className="wrap-anywhere font-medium">{ruleTitle(rule)}</div>
                <div className="wrap-anywhere text-xs text-muted-foreground">{[rule.category ? categories.name(rule.category) : kindLabel(rule.kind ?? "spending"), rule.account ? `only ${names.get(rule.account) ?? rule.account}` : null, rule.reason].filter(Boolean).join(" · ")}</div>
              </div>
              <div className="flex shrink-0 items-center">
                {needle ? null : <>
                  <Tip label="Move up"><Button variant="ghost" size="sm" className="h-8 px-1.5" disabled={moving || index === 0} onClick={() => move(index, index - 1)}><ArrowUp aria-hidden /><span className="sr-only">Move {label} up</span></Button></Tip>
                  <Tip label="Move down"><Button variant="ghost" size="sm" className="h-8 px-1.5" disabled={moving || index === rules.length - 1} onClick={() => move(index, index + 1)}><ArrowDown aria-hidden /><span className="sr-only">Move {label} down</span></Button></Tip>
                </>}
                <RuleDialog key={sha256} personId={personId} sha256={sha256} accounts={accounts} rule={rule} index={index} start={index === opened} onClose={() => { if (index !== opened) return; setOpened(undefined); router.replace("/settings/rules", { scroll: false }) }} trigger={<Tip label="Edit"><Button variant="ghost" size="sm" className="h-8 px-1.5"><PencilLine aria-hidden /><span className="sr-only">Edit the rule for {label}</span></Button></Tip>} />
                <ConfirmAction action={removeRule} fields={{ person_id: personId, index: String(index), sha256 }} title="Remove this rule?" confirm="Remove rule" cancel="Keep it"
                  trigger={<Tip label="Remove"><Button variant="ghost" size="sm" className="h-8 px-1.5"><Trash2 aria-hidden /><span className="sr-only">Remove the rule for {label}</span></Button></Tip>}>
                  New transactions from {label} won&rsquo;t be categorized by it any more. Past ones keep their category.
                </ConfirmAction>
              </div>
            </li>
          )
        })}
        {shown.length ? null : <li className="px-3 py-6 text-center text-sm text-muted-foreground">No rule matches &ldquo;{query}&rdquo;.</li>}
      </ol>
    </div>
  )
}
