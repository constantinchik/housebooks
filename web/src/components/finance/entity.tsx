import Link from "next/link"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import type { AccountPresentation } from "@/lib/finance/account-config"
import { monthLabel } from "@/lib/finance/view"
import { cn } from "@/lib/utils"

/** Links to the pages above this one; the title already names the page itself. */
export function Crumbs({ items }: { items: { label: string; href: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1">
      {items.map((item, i) => (
        <span key={item.href} className="flex items-center gap-1">
          {i > 0 ? <ChevronRight className="size-3" aria-hidden /> : null}
          <Link href={item.href} className="hover:text-foreground">{item.label}</Link>
        </span>
      ))}
    </nav>
  )
}

export function periodLabel(period: string): string {
  return /^\d{4}-\d{2}$/.test(period) ? monthLabel(period, "short") : period
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter((w) => /^[A-Za-z]/.test(w))
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("")
}

/** Institution colours back up private logos and configured account colours. */
export function accountColor(institution: string, presentation?: AccountPresentation): string {
  if (presentation?.color) return presentation.color
  const name = institution.toLowerCase()
  if (name.includes("amex") || name.includes("american express")) return "#1756a9"
  if (name.includes("cibc")) return "#9e153d"
  if (name.includes("shakepay")) return "#3446be"
  if (name.includes("rbc")) return "#084a89"
  if (name.includes("td")) return "#17723d"
  if (name.includes("scotia")) return "#aa2532"
  const colors = ["#3855a3", "#14675b", "#74367e", "#8a4725"]
  const index = [...name].reduce((sum, letter) => sum + letter.charCodeAt(0), 0) % colors.length
  return colors[index]
}

/** An account's logo on a transparent background; a theme-specific one when the config has a dark variant. */
export function AccountLogo({ id, presentation, className }: { id: string; presentation?: AccountPresentation; className?: string }) {
  const base = `/accounts/${encodeURIComponent(id)}/image`
  if (!presentation?.logoDark) {
    // eslint-disable-next-line @next/next/no-img-element -- private, auth-gated route
    return <img src={`${base}/logo`} alt="" className={className} />
  }
  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- private, auth-gated route */}
      <img src={`${base}/logo`} alt="" className={cn(className, "dark:hidden")} />
      {/* eslint-disable-next-line @next/next/no-img-element -- private, auth-gated route */}
      <img src={`${base}/logo-dark`} alt="" className={cn(className, "hidden dark:block")} />
    </>
  )
}

/** Mark sizes; "row" is for transaction rows, larger where their container has room. */
const MARK_SIZES = {
  sm: { image: "h-6 w-8", letters: "size-6 text-[10px]" },
  lg: { image: "h-10 w-12", letters: "size-10 text-sm" },
  row: { image: "h-7 w-11 @min-[32rem]:h-10 @min-[32rem]:w-16", letters: "h-7 w-11 text-xs @min-[32rem]:size-10 @min-[32rem]:text-sm" },
}

/** Account art from the private config, or a monogram in the account’s colour. */
export function AccountMark({ id, institution, presentation, size = "sm" }: { id: string; institution: string; presentation?: AccountPresentation; size?: keyof typeof MARK_SIZES }) {
  const { image, letters } = MARK_SIZES[size]
  if (presentation?.cardArt) {
    // eslint-disable-next-line @next/next/no-img-element -- private, auth-gated route
    return <img src={`/accounts/${encodeURIComponent(id)}/image/card`} alt="" className={cn("shrink-0 rounded-xs object-contain", image)} />
  }
  if (presentation?.logo) {
    // Same box as card art, so every account's mark reads at the same size.
    return <AccountLogo id={id} presentation={presentation} className={cn("shrink-0 object-contain", image)} />
  }
  return (
    <span
      aria-hidden
      className={cn(letters, "inline-flex shrink-0 items-center justify-center rounded-md font-mono font-semibold text-white")}
      style={{ background: accountColor(institution, presentation) }}
    >
      {initials(institution) || "?"}
    </span>
  )
}

export function accountLabel(name: string, presentation?: AccountPresentation): string {
  return presentation?.displayName ?? name
}

export function AccountLink({ id, name, institution, presentation }: { id: string; name: string; institution: string; presentation?: AccountPresentation }) {
  return (
    <Link href={`/accounts/${encodeURIComponent(id)}`} className="inline-flex min-w-0 max-w-full items-center gap-2 hover:underline">
      <AccountMark id={id} institution={institution} presentation={presentation} />
      <span className="min-w-0 whitespace-normal wrap-anywhere">{accountLabel(name, presentation)}</span>
    </Link>
  )
}

export function GroupMark({ group }: { group: { emoji: string | null; color: string | null } }) {
  if (group.emoji) return <span className="shrink-0" aria-hidden>{group.emoji}</span>
  if (group.color) return <span className="inline-block size-2 shrink-0 rounded-full" style={{ backgroundColor: group.color }} aria-hidden />
  return <span className="shrink-0" aria-hidden>📁</span>
}

/** A group's picture of the place; its emoji on a plain tile without one. Size and corners come from `className`. */
export function GroupPhoto({ group, className }: { group: { id: string; photo: string | null; emoji: string | null; color: string | null }; className?: string }) {
  return (
    <span className={cn("grid shrink-0 place-items-center overflow-hidden bg-muted text-xl", className)}>
      {group.photo ? (
        // The file name changes with the picture, so a new one shows at once.
        // eslint-disable-next-line @next/next/no-img-element -- private, auth-gated route
        <img src={`/api/group-photo/${group.id}?v=${group.photo.slice(0, 8)}`} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
      ) : <GroupMark group={group} />}
    </span>
  )
}

/** A link chip for a URL-backed filter. */
export function FilterChip({ href, active, children }: { href: string; active: boolean; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      aria-current={active ? "true" : undefined}
      className={cn(
        "inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 text-xs transition-colors",
        active ? "border-transparent bg-primary-soft font-medium text-link" : "border-border text-muted-foreground hover:bg-muted hover:text-foreground",
      )}
    >
      {children}
    </Link>
  )
}

export function Pager({ page, pages, href }: { page: number; pages: number; href: (page: number) => string }) {
  if (pages <= 1) return null
  const cls = "inline-flex h-8 items-center gap-1 rounded-md border border-border px-2.5 font-mono text-xs"
  return (
    <nav className="mt-4 flex items-center justify-center gap-3" aria-label="Pages">
      {page > 1 ? <Link className={`${cls} hover:bg-muted`} href={href(page - 1)}><ChevronLeft className="size-3.5" aria-hidden />Previous</Link> : <span className={`${cls} opacity-40`}>Previous</span>}
      <span className="font-mono text-xs text-muted-foreground">Page {page} of {pages}</span>
      {page < pages ? <Link className={`${cls} hover:bg-muted`} href={href(page + 1)}>Next<ChevronRight className="size-3.5" aria-hidden /></Link> : <span className={`${cls} opacity-40`}>Next</span>}
    </nav>
  )
}

export function kindLabel(kind: string): string {
  return kind === "spending" ? "Spending" : (NOT_SPENDING_LABELS[kind] ?? kind.replace(/_/g, " "))
}

/** Build a URL from the current filters with some values replaced (undefined removes). */
export function withParams(base: string, current: Record<string, string | string[] | undefined>, changes: Record<string, string | string[] | undefined>): string {
  const params = new URLSearchParams()
  const merged = { ...current, ...changes }
  for (const [key, value] of Object.entries(merged)) {
    if (value === undefined || value === "") continue
    for (const v of Array.isArray(value) ? value : [value]) if (v) params.append(key, v)
  }
  const query = params.toString()
  return query ? `${base}?${query}` : base
}
