"use client"

import { Skeleton } from "@/components/ui/skeleton"
import { SidebarTrigger, useInShell } from "@/components/ui/sidebar"

/**
 * Shown the moment a nav link is tapped, while the next page renders on the server. Without it
 * the old page stays put until the new one is ready, which reads as a tap that did nothing.
 */
export default function Loading() {
  if (!useInShell()) return null
  return (
    <div aria-busy="true" aria-label="Loading">
      <div className="flex min-h-11 items-center gap-2 py-2">
        <SidebarTrigger className="shrink-0 md:hidden" />
        <Skeleton className="h-7 w-40" />
      </div>
      <Skeleton className="mt-4 h-10 w-56" />
      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}
      </div>
      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  )
}
