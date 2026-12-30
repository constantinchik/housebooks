import Link from "next/link"
import { Check, ChevronRight, Landmark, Plug, Target, Upload } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"
import type { Setup } from "@/lib/finance/household"
import { cn } from "@/lib/utils"

/** First steps for a new person; finished ones are ticked, and the next one stands out. */
export function SetupCard({ setup, connections }: { setup: Setup; /** For the admin: whether an outside service is connected. */ connections?: boolean }) {
  const steps = [
    { done: setup.data, icon: Upload, title: "Upload your statements", detail: "Drop them all at once. Each one finds its account, or offers to add it.", href: "/statements/uploads" },
    { done: setup.accounts > 0, icon: Landmark, title: "Add accounts without statements", detail: "Investments, loans or cash: a balance is enough for Net Worth.", href: "/settings/accounts" },
    { done: setup.target, icon: Target, title: "Set an emergency cash target", detail: "Net Worth shows whether your cash covers it.", href: "/settings/net-worth" },
    ...(connections === undefined ? [] : [{ done: connections, icon: Plug, title: "Connect ChatGPT and Gmail", detail: "Optional. Reads any bank’s statements and adds purchases and trips from your email.", href: "/admin/connections" }]),
  ]
  const next = steps.findIndex((s) => !s.done)
  return (
    <Card className="max-w-2xl">
      <CardContent>
        <h2 className="text-lg font-semibold">Set up your finances</h2>
        <ol className="mt-3 grid gap-2">
          {steps.map(({ done, icon: Icon, title, detail, href }, i) => (
            <li key={title}>
              <Link href={href} className={cn("flex items-center gap-3 rounded-lg border p-3 transition-colors hover:bg-muted", i === next && "border-primary")}>
                <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-full", done ? "bg-success/15 text-success" : "bg-muted text-muted-foreground")}>
                  {done ? <Check className="size-4" aria-label="Done" /> : <Icon className="size-4" aria-hidden />}
                </span>
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{title}</span><span className="block text-xs text-muted-foreground">{detail}</span></span>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              </Link>
            </li>
          ))}
        </ol>
      </CardContent>
    </Card>
  )
}
