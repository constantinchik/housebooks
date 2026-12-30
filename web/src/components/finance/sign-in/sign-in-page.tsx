import { FinanceBrandMark } from "@/components/finance/finance-brand-mark"
import { Card, CardContent } from "@/components/ui/card"
import { ConnectionNotice } from "./connection-notice"

/** The one card of a page seen before signing in. */
export function SignInPage({ title, text, children }: { title: string; text?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-4 p-4">
      <Card>
        <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-5">
          <div className="flex items-center gap-2.5 font-semibold"><FinanceBrandMark expanded />Housebooks</div>
          <div><h1 className="wrap-anywhere text-xl font-semibold">{title}</h1>{text ? <p className="mt-1 text-sm text-muted-foreground">{text}</p> : null}</div>
          {children}
        </CardContent>
      </Card>
      <ConnectionNotice />
    </main>
  )
}
