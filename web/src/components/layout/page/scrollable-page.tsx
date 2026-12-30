import { cn } from "@/lib/utils"
import { PageFrame } from "./page-frame"

interface ScrollablePageProps {
  heading?: React.ReactNode
  children: React.ReactNode
  className?: string
}

export function ScrollablePage({
  heading,
  children,
  className,
}: ScrollablePageProps) {
  return (
    <PageFrame
      heading={heading}
      className={cn("max-w-[1120px] mx-auto", className)}
    >
      <div data-page-content className="min-h-full space-y-6 p-4 md:p-6">
        {children}
      </div>
    </PageFrame>
  )
}
