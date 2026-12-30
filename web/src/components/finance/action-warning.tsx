import { CircleAlert } from "lucide-react"
import { Tip } from "@/components/finance/tip"
import { cn } from "@/lib/utils"

export function ActionWarning({ label, className }: { label: string; className?: string }) {
  return (
    <Tip label={label}>
      <span className={cn("inline-flex shrink-0 text-warning", className)}>
        <CircleAlert className="size-4" aria-hidden />
        <span className="sr-only">{label}</span>
      </span>
    </Tip>
  )
}
