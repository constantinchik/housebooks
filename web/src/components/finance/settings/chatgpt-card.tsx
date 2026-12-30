"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { connectChatgpt, disconnectChatgpt, saveModels } from "@/app/settings/household-actions"
import { CopyBox } from "@/components/finance/copy-box"
import { ChatgptLogo } from "@/components/finance/service-logos"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { DisconnectButton } from "./disconnect-button"
import { Field, Status, useSaved } from "./form-bits"
import { CheckButton, OnFor, Out, ServiceCard, Steps } from "./service-parts"

export type AiStatus = { available: boolean; connected: boolean; model?: string; small_model?: string; login: { url: string; code: string; expires_at: string } | null }

/** Chosen by the admin; null is the app's own. */
export type Models = { large: string | null; small: string | null }

/** The household's one ChatGPT sign-in: a code from here is entered on OpenAI's page. */
export function ChatgptCard({ ai, models, people }: { ai: AiStatus; models: Models; people: string[] }) {
  const router = useRouter()
  const [state, action, pending] = useSaved(connectChatgpt)
  const [wasWaiting, setWasWaiting] = useState(Boolean(ai.login))
  if (ai.login && !wasWaiting) setWasWaiting(true)
  const waiting = Boolean(ai.login) && !ai.connected
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(() => router.refresh(), 3000)
    return () => clearInterval(timer)
  }, [waiting, router])
  const what = "Reads statements from any bank, scans too, names and sorts shops the app doesn’t know, and explains single transactions. It uses your own ChatGPT plan, no API key."
  if (!ai.available) return (
    <ServiceCard logo={<ChatgptLogo className="size-5 shrink-0" />} name="ChatGPT" state="Not running" tone="warning" what={what}>
      <p className="mt-3 text-sm text-warning">The part that talks to ChatGPT (finance-ai) doesn&rsquo;t answer. Restart the app; if that doesn&rsquo;t help, look at its log.</p>
    </ServiceCard>
  )
  return (
    <ServiceCard logo={<ChatgptLogo className="size-5 shrink-0" />} name="ChatGPT" state={ai.connected ? "Connected" : "Not connected"} tone={ai.connected ? "success" : "outline"} what={what}
      action={ai.connected ? <DisconnectButton service="ChatGPT" action={disconnectChatgpt} className="-my-1.5 -mr-1.5">Statements that need AI wait until you connect again. Everything already imported stays.</DisconnectButton>
        : waiting ? null : <form action={action}><Button type="submit" size="sm" disabled={pending}>{pending ? "Getting a code…" : "Connect"}</Button></form>}>
      {waiting && ai.login ? (
        <div className="mt-4 border-t pt-4"><Steps>
          <li>In ChatGPT, open Settings → Security and allow <b>device code</b> sign-in for Codex. In a company&rsquo;s workspace, its admin has to allow it.</li>
          <li><Out href={ai.login.url}>Open OpenAI&rsquo;s sign-in page</Out> and sign in.</li>
          <li>Enter this code:<div className="mt-1.5"><CopyBox key={ai.login.code} value={ai.login.code} label="sign-in code" className="text-lg font-semibold tracking-widest" /></div></li>
          <li className="text-muted-foreground" role="status">This page updates by itself once you&rsquo;re done. The code works for 15 minutes.</li>
        </Steps></div>
      ) : null}
      {!waiting && !ai.connected && wasWaiting ? <p className="mt-3 text-sm text-warning">The code expired or was cancelled. Connect again for a new one.</p> : null}
      <Status state={state.error ? state : {}} />
      {ai.connected ? <>
        <p className="mt-3 text-sm text-muted-foreground"><OnFor people={people} /></p>
        <div className="mt-4 flex flex-wrap items-start gap-2"><ModelsDialog ai={ai} models={models} /><CheckButton service="chatgpt" slow="Asking both models. This can take a minute." /></div>
      </> : null}
    </ServiceCard>
  )
}

/** Only for when OpenAI renames or retires a model: empty fields use the ones the app came with. */
function ModelsDialog({ ai, models }: { ai: AiStatus; models: Models }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSaved(saveModels, () => setOpen(false))
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm">Models</Button></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>ChatGPT models</DialogTitle><DialogDescription>Leave a field empty for the model the app came with. After a change, check that it works.</DialogDescription></DialogHeader>
        <form action={action} className="grid gap-4">
          <Field id="ai-model" label="For statements and hard questions"><Input id="ai-model" name="ai_model" defaultValue={models.large ?? ""} placeholder={ai.model} maxLength={60} autoComplete="off" autoCapitalize="none" spellCheck={false} /></Field>
          <Field id="ai-small" label="For names and sorting"><Input id="ai-small" name="ai_small_model" defaultValue={models.small ?? ""} placeholder={ai.small_model} maxLength={60} autoComplete="off" autoCapitalize="none" spellCheck={false} /></Field>
          <Status state={state.error ? state : {}} />
          <DialogFooter className="sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
