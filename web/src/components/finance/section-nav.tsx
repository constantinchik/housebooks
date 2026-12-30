"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import type { LucideIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { ActionWarning } from "./action-warning"

export type Section = { href: string; title: string; icon: LucideIcon; count?: number; warning?: string | null }

/** Sections on the left (a row on phones), the chosen section's form beside them. */
export function SectionLayout({ nav, children }: { nav: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-[13rem_minmax(0,1fr)] md:gap-6">
      <aside className="min-w-0 md:sticky md:top-4 md:self-start">{nav}</aside>
      <section className="min-w-0">{children}</section>
    </div>
  )
}

/** Section list: a column beside the form on wide screens, wrapped above it on phones so the open one is always in view. */
export function SectionNav({ label, sections }: { label: string; sections: Section[] }) {
  const pathname = usePathname() ?? ""
  return (
    <nav aria-label={label}>
      <ul className="flex flex-wrap gap-1 md:flex-col">
        {sections.map(({ href, title, icon: Icon, count, warning }) => {
          const active = pathname === href || pathname.startsWith(`${href}/`)
          return (
            <li key={href}>
              <Link href={href} aria-current={active ? "page" : undefined}
                className={cn("flex items-center gap-2 whitespace-nowrap rounded-md px-3 py-2 text-sm",
                  active ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}>
                <Icon className="size-4" aria-hidden />{title}
                {warning ? <ActionWarning label={warning} className="ml-auto" /> : null}
                {count ? <span className="ml-auto rounded-full bg-primary px-1.5 text-xs font-medium text-primary-foreground">{count}<span className="sr-only"> waiting to join</span></span> : null}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
