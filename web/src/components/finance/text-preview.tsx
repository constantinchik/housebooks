"use client"

import { useEffect, useState } from "react"

/**
 * A text original (CSV) shown in the page's own colours. An iframe would show the browser's
 * plain-text page, which can't follow the app's light/dark toggle. React escapes the text.
 */
export function TextPreview({ url, title }: { url: string; title: string }) {
  const [text, setText] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    fetch(url, { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error(`Couldn't load the file (${response.status}).`)
        const body = await response.text()
        if (alive) setText(body)
      })
      .catch((reason: unknown) => { if (alive) setError(reason instanceof Error ? reason.message : String(reason)) })
    return () => { alive = false }
  }, [url])
  return (
    <pre aria-label={title} tabIndex={0} className="h-[70vh] w-full overflow-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs leading-5 text-foreground">
      {error ?? text ?? "Loading…"}
    </pre>
  )
}
