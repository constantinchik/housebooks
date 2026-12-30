import Link from "next/link"
import { headers } from "next/headers"
import { LockOpen } from "lucide-react"
import { Tip } from "@/components/finance/tip"
import { connectionOf } from "@/lib/finance/connection"
import { cn } from "@/lib/utils"

/**
 * Shown for as long as the app is used over plain HTTP on a network. It can't be dismissed: the way to remove it is a
 * safer setup, which the guide explains.
 */
export async function ConnectionNotice({ className }: { className?: string }) {
  if (connectionOf(await headers()) !== "open") return null
  return (
    <div className={cn("flex items-start gap-3 rounded-lg border border-warning bg-warning-soft p-3 text-sm", className)}>
      <LockOpen className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <p className="min-w-0"><b className="font-semibold">This connection isn&rsquo;t encrypted.</b> Others on this network could read passwords and finances. <Link href="/connection" className="whitespace-nowrap text-link underline underline-offset-4">Compare safer setups</Link></p>
    </div>
  )
}

/** The same warning on every page of the app, as one line at the foot of the sidebar. */
export async function ConnectionSidebarNotice() {
  if (connectionOf(await headers()) !== "open") return null
  return (
    <Tip label="This connection isn’t encrypted. Compare safer setups" side="right">
      <Link href="/connection" className="sidebar-footer-control" aria-label="This connection isn’t encrypted. Compare safer setups">
        <LockOpen className="size-5 shrink-0 text-warning" aria-hidden />
        <span data-sidebar-label className="text-[11px] leading-4 text-warning">Not encrypted</span>
      </Link>
    </Tip>
  )
}
