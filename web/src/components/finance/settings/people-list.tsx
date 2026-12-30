"use client"

import { Tip } from "@/components/finance/tip"
import { useActionState, useState, useTransition } from "react"
import { Check, Copy, KeyRound, PencilLine, UserPlus } from "lucide-react"
import { answerRequest, setPerson, setSwitch } from "@/app/settings/household-actions"
import { cancelInvite, invitePerson, newPasswordLink, type CodeResult } from "@/app/sign-in/actions"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { CopyBox, useCopy } from "@/components/finance/copy-box"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import type { AdminPerson, Invite, JoinRequest } from "@/lib/finance/household"
import { Field, Status, useSaved } from "./form-bits"

function CopyButton({ value, label }: { value: string; label: string }) {
  const [state, copy] = useCopy(value)
  return <Button type="button" variant="outline" size="sm" onClick={copy}>{state === "copied" ? <Check aria-hidden /> : <Copy aria-hidden />}<span role="status">{state === "copied" ? "Copied" : state === "failed" ? "Couldn’t copy" : label}</span></Button>
}

/** Applies at once; goes back and says why if the server refuses. */
function FeatureSwitch({ person, name, on, label }: { person: AdminPerson; name: string; on: boolean; label: string }) {
  const [shown, setShown] = useState(on)
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const id = `${person.id}-${name}`
  return (
    <div className="min-w-0">
      <div className="flex min-h-9 items-center gap-2.5">
        <Switch id={id} checked={shown} disabled={pending || !person.active} onCheckedChange={(next) => {
          setShown(next)
          setError(undefined)
          start(async () => {
            const result = await setSwitch(person.id, name, next)
            if (result.error) { setShown(!next); setError(result.error) }
          })
        }} />
        <label htmlFor={id} className="text-sm">{label}</label>
      </div>
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
    </div>
  )
}

function EditPerson({ person, self, signsInAs }: { person: AdminPerson; self: boolean; signsInAs: string | null }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSaved(setPerson, () => setOpen(false))
  const [admin, setAdmin] = useState(person.admin)
  return (
    <Dialog open={open} onOpenChange={(value) => { setAdmin(person.admin); setOpen(value) }}>
      <DialogTrigger asChild><Tip label={`Edit ${person.name}`}><Button variant="ghost" size="sm" className="h-9 px-2.5"><PencilLine aria-hidden /><span className="sr-only">Edit {person.name}</span></Button></Tip></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle className="wrap-anywhere">{person.name}</DialogTitle><DialogDescription>{signsInAs ? `Signs in as ${signsInAs}.` : "Name and role."}</DialogDescription></DialogHeader>
        <form action={action} className="grid gap-4">
          <input type="hidden" name="person_id" value={person.id} />
          <Field id="pe-name" label="Name"><Input id="pe-name" name="display_name" maxLength={60} required defaultValue={person.name} /></Field>
          {self ? null : (
            <div className="flex items-start gap-3">
              <Switch id="pe-admin" checked={admin} onCheckedChange={setAdmin} />
              <input type="hidden" name="is_admin" value={admin ? "1" : "0"} />
              <label htmlFor="pe-admin" className="text-sm">Admin<span className="block text-xs text-muted-foreground">Can approve people and change these switches. Doesn&rsquo;t show them anyone&rsquo;s finances.</span></label>
            </div>
          )}
          <Status state={state} />
          <DialogFooter className="sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Makes a one-time link and shows it once: only its hash is kept. */
function LinkDialog({ action: run, trigger, title, text, submit, children }: {
  action: (previous: CodeResult, form: FormData) => Promise<CodeResult>; trigger: React.ReactNode; title: string; text: React.ReactNode; submit: string; children: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle className="wrap-anywhere">{title}</DialogTitle><DialogDescription>{text}</DialogDescription></DialogHeader>
        <LinkForm action={run} submit={submit} close={() => setOpen(false)}>{children}</LinkForm>
      </DialogContent>
    </Dialog>
  )
}

function LinkForm({ action: run, submit, close, children }: { action: (previous: CodeResult, form: FormData) => Promise<CodeResult>; submit: string; close: () => void; children: React.ReactNode }) {
  const [state, action, pending] = useActionState<CodeResult, FormData>(run, {})
  if (state.link) return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <CopyBox value={state.link} label="link" />
      <p className="text-sm text-muted-foreground">Copy it now: it isn&rsquo;t shown again. It works once, for {state.days === 1 ? "a day" : `${state.days} days`}. Send it only to them, because whoever opens it chooses the password.</p>
      <DialogFooter><Button type="button" onClick={close}>Done</Button></DialogFooter>
    </div>
  )
  return (
    <form action={action} className="grid gap-4">
      {children}
      <Status state={state.error ? state : {}} />
      <DialogFooter className="sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={close}>Cancel</Button>
        <Button type="submit" disabled={pending}>{pending ? "Making the link…" : submit}</Button>
      </DialogFooter>
    </form>
  )
}

function PasswordLink({ person }: { person: AdminPerson }) {
  return (
    <LinkDialog action={newPasswordLink} submit="Make link" title={person.loginName ? `New password for ${person.name}?` : `Let ${person.name} sign in?`}
      text={person.loginName ? "You get a link with which they choose a new password. Until they use it, the old one keeps working." : "You get a link with which they choose a name and password."}
      trigger={<Tip label={person.loginName ? "Forgot password" : "Make a sign-in link"}><Button variant="ghost" size="sm" className="h-9 px-2.5"><KeyRound aria-hidden /><span className="sr-only">Make a sign-in link for {person.name}</span></Button></Tip>}>
      <input type="hidden" name="person_id" value={person.id} />
    </LinkDialog>
  )
}

function Invites({ invites }: { invites: Invite[] }) {
  return (
    <ul className="divide-y rounded-lg border">
      {invites.map((i) => (
        <li key={i.id} className="flex items-center justify-between gap-3 px-3 py-3">
          <div className="min-w-0"><div className="wrap-anywhere text-sm font-medium">{i.name}</div><div className="text-xs text-muted-foreground">{i.expired ? "The link ran out" : `Link works until ${i.expiresAt.slice(0, 10)}`}</div></div>
          <ConfirmAction action={cancelInvite} fields={{ link: i.id }} title={`Cancel the invite for ${i.name}?`} confirm="Cancel invite" cancel="Keep" trigger={<Button variant="outline" size="sm">Cancel</Button>}>
            The link stops working. You can invite them again.
          </ConfirmAction>
        </li>
      ))}
    </ul>
  )
}

function Requests({ requests }: { requests: JoinRequest[] }) {
  return (
    <ul className="divide-y rounded-lg border border-primary">
      {requests.map((r) => (
        <li key={r.subject} className="flex flex-wrap items-center justify-between gap-3 px-3 py-3">
          <div className="min-w-0"><div className="wrap-anywhere text-sm font-medium">{r.name}</div><div className="wrap-anywhere text-xs text-muted-foreground">{[r.username, `asked ${r.askedAt.slice(0, 10)}`].filter(Boolean).join(" · ")}</div></div>
          <div className="flex gap-2">
            <ConfirmAction action={answerRequest} fields={{ request: r.subject, approve: "0" }} title={`Dismiss ${r.name}?`} confirm="Dismiss" trigger={<Button variant="outline" size="sm">Dismiss</Button>}>
              They stay out. You can still approve them later under Dismissed.
            </ConfirmAction>
            <ConfirmAction action={answerRequest} fields={{ request: r.subject, approve: "1" }} title={`Let ${r.name} in?`} confirm="Approve" trigger={<Button size="sm">Approve</Button>}>
              They get their own empty space. They can&rsquo;t see your finances, and you can&rsquo;t see theirs. AI parsing and Gmail stay off until you turn them on.
            </ConfirmAction>
          </div>
        </li>
      ))}
    </ul>
  )
}

export function PeopleList({ people, invites, password, waiting, dismissed, selfId, inviteUrl }: { people: AdminPerson[]; invites: Invite[]; /** People sign in here, not through Authentik. */ password: boolean; waiting: JoinRequest[]; dismissed: JoinRequest[]; selfId: string; inviteUrl: string }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      {waiting.length ? <section aria-labelledby="waiting"><h3 id="waiting" className="mb-2 text-sm font-semibold">Waiting to join</h3><Requests requests={waiting} /></section> : null}
      <ul className="divide-y rounded-lg border">
        {people.map((p) => (
          <li key={p.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 px-3 py-3">
            <div className="min-w-0 self-center">
              <div className="flex flex-wrap items-center gap-2 text-sm font-medium"><span className="wrap-anywhere">{p.name}</span>
                {p.id === selfId ? <Badge variant="outline">You</Badge> : null}{p.admin ? <Badge variant="secondary">Admin</Badge> : null}{p.active ? null : <Badge variant="warning">Paused</Badge>}</div>
              <div className="wrap-anywhere text-xs text-muted-foreground">{[password ? p.loginName : p.username, (password ? p.loginName : p.linked) ? null : "can’t sign in yet", p.gmailStatus === "connected" ? "Gmail connected" : p.gmailStatus === "expired" ? "Gmail needs reconnecting" : null].filter(Boolean).join(" · ")}</div>
            </div>
            <div className="flex items-center gap-1">
              {password && p.active && p.id !== selfId ? <PasswordLink person={p} /> : null}
              <EditPerson person={p} self={p.id === selfId} signsInAs={password ? p.loginName : p.username} />
              {p.id === selfId ? null : p.active ? (
                <ConfirmAction action={setPerson} fields={{ person_id: p.id, active: "0" }} title={`Pause ${p.name}?`} confirm="Pause" trigger={<Button variant="outline" size="sm">Pause</Button>}>
                  They can&rsquo;t open the app and their Gmail isn&rsquo;t read. Their data is kept, and you can resume them any time.
                </ConfirmAction>
              ) : (
                <ConfirmAction action={setPerson} fields={{ person_id: p.id, active: "1" }} title={`Resume ${p.name}?`} confirm="Resume" trigger={<Button size="sm">Resume</Button>}>
                  They can open the app again, with everything as they left it.
                </ConfirmAction>
              )}
            </div>
            <div className="col-span-2 flex flex-wrap gap-x-6">
              <FeatureSwitch key={`ai-${p.aiParsing}`} person={p} name="ai_parsing" on={p.aiParsing} label="AI statement parsing" />
              <FeatureSwitch key={`mail-${p.gmailImport}`} person={p} name="gmail_import" on={p.gmailImport} label="Gmail import" />
            </div>
          </li>
        ))}
      </ul>
      {password && invites.length ? <section aria-labelledby="invited"><h3 id="invited" className="mb-2 text-sm font-semibold">Invited</h3><Invites invites={invites} /></section> : null}
      {password ? (
        <LinkDialog action={invitePerson} submit="Make link" title="Invite someone" text="They get their own empty space. They can’t see your finances, and you can’t see theirs."
          trigger={<Button variant="outline" className="justify-self-start"><UserPlus aria-hidden />Invite someone</Button>}>
          <Field id="invite-name" label="Their name"><Input id="invite-name" name="name" maxLength={60} required autoComplete="off" /></Field>
        </LinkDialog>
      ) : <section className="rounded-lg border border-dashed p-4">
        <h3 className="text-sm font-semibold">Invite someone</h3>
        <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
          <li>Give them an Authentik login that may open Housebooks, and access to your home network or VPN.</li>
          <li>Send them the link. They sign in and choose &ldquo;Ask to join&rdquo;.</li>
          <li>Approve them here.</li>
        </ol>
        <div className="mt-3"><CopyButton value={inviteUrl} label="Copy link" /></div>
      </section>}
      {dismissed.length ? (
        <details className="rounded-lg border"><summary className="cursor-pointer px-3 py-3 text-sm font-medium">Dismissed ({dismissed.length})</summary>
          <ul className="divide-y border-t">{dismissed.map((r) => (
            <li key={r.subject} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span className="min-w-0 wrap-anywhere">{r.name}{r.username ? <span className="text-muted-foreground"> · {r.username}</span> : null}</span>
              <ConfirmAction action={answerRequest} fields={{ request: r.subject, approve: "1" }} title={`Let ${r.name} in?`} confirm="Approve" trigger={<Button variant="outline" size="sm">Approve</Button>}>They get their own empty space, with AI parsing and Gmail off.</ConfirmAction></li>
          ))}</ul>
        </details>
      ) : null}
    </div>
  )
}
