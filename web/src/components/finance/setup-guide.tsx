"use client"

import { useActionState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Check, ChevronRight, House, Landmark, type LucideIcon, Plug, Share2, Upload, Users } from "lucide-react"
import { finishGuide } from "@/app/setup/actions"
import { HouseholdForm, type HouseholdValues } from "@/components/finance/settings/household-form"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export type GuideStep = "household" | "connections" | "people" | "sharing" | "money"
const STEPS: Record<GuideStep, { title: string; icon: LucideIcon }> = {
  household: { title: "Household", icon: House }, connections: { title: "Connections", icon: Plug }, people: { title: "People", icon: Users },
  sharing: { title: "Sharing", icon: Share2 }, money: { title: "Your money", icon: Landmark },
}

const href = (step: GuideStep) => `/setup?step=${step}`

/** Where you are in the guide; every step can be opened in any order. */
export function GuideSteps({ steps, current }: { steps: GuideStep[]; current: GuideStep }) {
  const at = steps.indexOf(current)
  if (steps.length < 2) return null
  return (
    <nav aria-label="Setup steps" className="mb-6">
      <ol className="flex flex-wrap gap-1">
        {steps.map((step, i) => {
          const { title, icon: Icon } = STEPS[step]
          return (
            <li key={step}>
              <Link href={href(step)} aria-current={i === at ? "step" : undefined}
                className={cn("flex h-9 items-center gap-2 rounded-md px-3 text-sm whitespace-nowrap", i === at ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}>
                {i < at ? <Check className="size-4 text-success" aria-hidden /> : <Icon className="size-4" aria-hidden />}
                <span className={i === at ? undefined : "max-sm:sr-only"}>{title}</span>
              </Link>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/** Under a step that saves by itself. */
export function GuideNext({ to }: { to: GuideStep }) {
  return <div className="mt-6"><Button asChild><Link href={href(to)}>Continue</Link></Button></div>
}

/** The first step saves what was chosen and goes on. */
export function GuideHousehold({ values, zones, to }: { values: HouseholdValues; zones: string[]; to: GuideStep }) {
  const router = useRouter()
  return <HouseholdForm values={values} zones={zones} submit="Save and continue" onSaved={() => router.push(href(to))} />
}

export function SkipGuide() {
  const [state, action, pending] = useActionState(finishGuide, {})
  return (
    <form action={action} className="flex items-center gap-2">
      {state.error ? <span className="text-sm text-destructive" role="alert">{state.error}</span> : null}
      <Button type="submit" variant="ghost" size="sm" disabled={pending}>Skip the guide</Button>
    </form>
  )
}

const CHOICES = [
  { to: "/statements/uploads", icon: Upload, title: "Upload statements", detail: "Drop PDFs or CSVs, all at once if you like. Each finds its account or offers to add it, and nothing is imported before you confirm." },
  { to: "/settings/accounts", icon: Landmark, title: "Add an account by hand", detail: "Cash, investments or loans: a balance is enough for Net Worth." },
  { to: "/", icon: House, title: "Look around first", detail: "You can do both any time, from Statements and Settings." },
]

/** The last step: each choice ends the guide and opens the page for it. */
export function GuideMoney() {
  const [state, action, pending] = useActionState(finishGuide, {})
  return (
    <form action={action} className="grid max-w-2xl gap-2">
      {CHOICES.map(({ to, icon: Icon, title, detail }, i) => (
        <button key={to} type="submit" name="to" value={to} disabled={pending}
          className={cn("flex items-center gap-3 rounded-lg border p-3 text-left font-sans transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50", i === 0 && "border-primary")}>
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground"><Icon className="size-4" aria-hidden /></span>
          <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{title}</span><span className="block text-xs text-muted-foreground">{detail}</span></span>
          <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      ))}
      {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
    </form>
  )
}
