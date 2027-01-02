"use client"

import { useState, useTransition } from "react"
import type { UploadResult } from "@/app/statements/upload-actions"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

/** What the AI needs to know to go on: the likely answers as buttons, anything else in words. */
export function TellForm({ id, ask, action, submit = "Read again" }: { id: number; ask: { question: string; options: string[] }; action: (id: number, text: string) => Promise<UploadResult>; submit?: string }) {
  const [text, setText] = useState("")
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const send = (answer: string) => start(async () => setError((await action(id, answer)).error))
  const field = `up-tell-${id}`
  return (
    <form className="grid gap-2 rounded-lg border border-primary/60 p-3" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send(text) }}>
      <label htmlFor={field} className="wrap-anywhere text-sm font-medium">{ask.question}</label>
      {ask.options.length ? <div className="flex flex-wrap gap-2">{ask.options.map((o) => <Button key={o} type="button" size="sm" variant="outline" className="h-auto min-h-8 max-w-full whitespace-normal py-1 text-left" disabled={pending} onClick={() => send(o)}>{o}</Button>)}</div> : null}
      <div className="flex gap-2">
        <Input id={field} value={text} maxLength={300} disabled={pending} placeholder={ask.options.length ? "Something else" : "Your answer"} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" disabled={pending || !text.trim()}>{pending ? "Sending…" : submit}</Button>
      </div>
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
    </form>
  )
}
