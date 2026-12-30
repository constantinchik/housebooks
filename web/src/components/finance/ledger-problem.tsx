import { TriangleAlert } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"

/** Fail closed: a ledger problem shows this, never partial numbers. */
export function LedgerProblem({ message }: { message: string }) {
  return (
    <Card>
      <CardContent className="flex items-start gap-3 py-2">
        <TriangleAlert className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden />
        <div>
          <p className="font-mono text-sm font-semibold">The ledger can&apos;t be read</p>
          <p className="mt-1 text-sm text-muted-foreground">{message}</p>
        </div>
      </CardContent>
    </Card>
  )
}
