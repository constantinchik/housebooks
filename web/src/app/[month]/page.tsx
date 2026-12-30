import { notFound, permanentRedirect } from "next/navigation"
import { isMonth } from "@/lib/finance/summary"
import { spendingHref } from "@/lib/finance/view"

/** Month pages moved under /spending (2026-12); old bookmarks keep working. */
export default async function OldMonthPage({ params }: { params: Promise<{ month: string }> }) {
  const { month } = await params
  if (!isMonth(month)) notFound()
  permanentRedirect(spendingHref(month))
}
