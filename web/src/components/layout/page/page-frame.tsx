import { cn } from "@/lib/utils"

interface PageFrameProps {
  heading?: React.ReactNode
  children: React.ReactNode
  footer?: React.ReactNode
  className?: string
  contentClassName?: string
}

/** Navigation never participates in body scrolling or sticky positioning. */
export function PageFrame({
  heading,
  children,
  footer,
  className,
  contentClassName,
}: PageFrameProps) {
  return (
    <main
      data-page-frame
      className={cn(
        "flex min-h-0 min-w-0 flex-1 flex-col w-full overflow-hidden",
        className
      )}
    >
      {heading && (
        <div data-page-header className="shrink-0 px-4 py-2 md:px-6">
          {heading}
        </div>
      )}
      <div
        data-page-scrollport
        className={cn(
          "min-h-0 min-w-0 flex-1 overflow-auto overscroll-y-contain",
          contentClassName
        )}
      >
        {children}
      </div>
      {footer}
    </main>
  )
}
