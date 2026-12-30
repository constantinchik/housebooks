"use client"

import { LedgerProblem } from "@/components/finance/ledger-problem"

/** Unexpected failures render a clear problem state, never partial data. */
export default function ErrorPage({ error }: { error: Error & { digest?: string } }) {
  return <LedgerProblem message={`Unexpected error${error.digest ? ` (${error.digest})` : ""}. Check the server log.`} />
}
