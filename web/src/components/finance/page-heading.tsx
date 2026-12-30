import Link from "next/link"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { PageDescription, PageHeading as BasePageHeading } from "@/components/layout/page/page-heading"

/** For heading buttons with an icon and a `max-sm:sr-only` label: a square icon on phones, so the title keeps its room. */
export const iconOnPhones = "max-sm:size-9 max-sm:px-0 max-sm:has-[>svg]:px-0"

/**
 * The page heading (title row, mobile sidebar trigger, actions; deliberately no back button), pinned to the
 * top of the scroll area like The non-scrolling heading. Breadcrumbs and the summary line
 * sit under it as the page description.
 */
export function PageHeading({
  eyebrow,
  icon,
  info,
  title,
  beside,
  pending,
  total,
  children,
}: {
  eyebrow?: React.ReactNode
  icon?: React.ReactNode
  /** What the page is for; the title becomes its hint. */
  info?: React.ReactNode
  title: string
  /** Next to the title, such as the id to copy. On phones it ends the breadcrumb row, so the title keeps its room. */
  beside?: React.ReactNode
  /** The title is about to change: a skeleton stands in for it. */
  pending?: boolean
  total?: React.ReactNode
  children?: React.ReactNode
}) {
  return (
    <>
      <div className="sticky top-0 z-20 -mx-3 -mt-3 bg-background px-3 py-2 md:-mx-6 md:-mt-6 md:px-6">
        <BasePageHeading title={title} pending={pending} beside={beside && eyebrow ? <span className="contents max-sm:hidden">{beside}</span> : beside} icon={icon} info={info} actions={children} />
      </div>
      {eyebrow || total ? (
        <div className="mb-6 mt-1 flex flex-col gap-1">
          {eyebrow ? (
            <div className="flex items-center justify-between gap-3">
              <div className="eyebrow min-w-0">{eyebrow}</div>
              {beside ? <span className="shrink-0 sm:hidden">{beside}</span> : null}
            </div>
          ) : null}
          {total ? <PageDescription>{total}</PageDescription> : null}
        </div>
      ) : (
        <div className="mb-4" />
      )}
    </>
  )
}

/** Older ← → newer pager; disabled ends are rendered as inert text. */
export function MonthPager({ older, newer, href, olderLabel, newerLabel }: { older?: string; newer?: string; href: (month: string) => string; olderLabel?: string; newerLabel?: string }) {
  const cls = "inline-flex min-h-9 min-w-9 items-center justify-center gap-1 rounded-md border border-border px-2 font-mono text-xs"
  return (
    <nav className="flex gap-1.5 sm:gap-2" aria-label="Month navigation">
      {older ? (
        <Link className={`${cls} hover:bg-muted`} href={href(older)} aria-label={`Older month${olderLabel ? `, ${olderLabel}` : ""}`}>
          <ChevronLeft className="size-3.5" aria-hidden /><span className="hidden sm:inline">{olderLabel ?? "Older"}</span>
        </Link>
      ) : (
        <span className={`${cls} opacity-40`} aria-disabled><ChevronLeft className="size-3.5" aria-hidden /><span className="sr-only sm:not-sr-only">Older</span></span>
      )}
      {newer ? (
        <Link className={`${cls} hover:bg-muted`} href={href(newer)} aria-label={`Newer month${newerLabel ? `, ${newerLabel}` : ""}`}>
          <span className="hidden sm:inline">{newerLabel ?? "Newer"}</span><ChevronRight className="size-3.5" aria-hidden />
        </Link>
      ) : (
        <span className={`${cls} opacity-40`} aria-disabled><span className="sr-only sm:not-sr-only">Newer</span><ChevronRight className="size-3.5" aria-hidden /></span>
      )}
    </nav>
  )
}
