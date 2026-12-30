"use client"

import { Ellipsis } from "lucide-react"
import { Hint } from "@/components/finance/hint"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { SidebarTrigger, useSidebar } from "@/components/ui/sidebar"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover"
import { cn } from "@/lib/utils"

interface PageHeadingProps {
  title: string
  /** Shows a skeleton in the title's place until it is known. */
  pending?: boolean
  /** Sits next to the title, and under it when there is no room. */
  beside?: React.ReactNode
  /** Shown before the title, such as an account's logo. */
  icon?: React.ReactNode
  /** What the page is for; makes the title a hint. */
  info?: React.ReactNode
  actions?: React.ReactNode
  secondaryActions?: React.ReactNode
  compact?: boolean
  className?: string
}

/**
 * A single, non-scrolling title/action row; explanatory copy belongs in the body.
 * No back button: a fixed "back" target is wrong whenever you arrived from elsewhere. Use the
 * browser's back, and breadcrumbs for the page's place in the hierarchy.
 */
export function PageHeading({
  title,
  pending = false,
  beside,
  icon,
  info,
  actions,
  secondaryActions,
  compact = false,
  className,
}: PageHeadingProps) {
  const { isMobile } = useSidebar()
  return (
    <div
      data-page-heading
      className={cn(
        "page-heading",
        compact && "page-heading-compact",
        className
      )}
    >
      <div className="page-heading-title-row flex min-w-0 flex-1 items-center gap-2">
        <SidebarTrigger className="md:hidden shrink-0" />
        {icon ? <span className="flex shrink-0 items-center">{icon}</span> : null}
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <h1
          className={cn(
            "min-w-0 font-mono font-semibold leading-tight tracking-tight wrap-anywhere",
            compact ? "text-lg" : "text-xl md:text-2xl"
          )}
        >
          {pending ? <><Skeleton className="h-7 w-56 max-w-full" aria-hidden /><span className="sr-only">{title}</span></> : info ? <Hint text={title}>{info}</Hint> : title}
        </h1>
          {beside}
        </div>
      </div>
      {(actions || secondaryActions) && (
        <div className="page-heading-actions">
          {actions}
          {secondaryActions &&
            (isMobile ? (
              <Popover>
                <PopoverTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="size-11"
                    aria-label={`More ${title.toLowerCase()} actions`}
                  >
                    <Ellipsis aria-hidden="true" />
                  </Button>
                </PopoverTrigger>
                <PopoverContent
                  align="end"
                  collisionPadding={8}
                  className="max-w-[calc(100vw-16px)]"
                >
                  <div className="flex flex-col gap-3">{secondaryActions}</div>
                </PopoverContent>
              </Popover>
            ) : (
              secondaryActions
            ))}
        </div>
      )}
    </div>
  )
}

export function PageDescription({
  className,
  ...props
}: React.ComponentProps<"p">) {
  return (
    <p
      className={cn(
        "page-description text-sm text-muted-foreground",
        className
      )}
      {...props}
    />
  )
}
