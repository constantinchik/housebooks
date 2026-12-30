import { notFound, permanentRedirect } from "next/navigation"
import { loadCategories } from "@/lib/finance/category-list"
import { isMonth } from "@/lib/finance/summary"
import { spendingHref } from "@/lib/finance/view"

/** Category pages moved under /spending (2026-12); old bookmarks keep working. */
export default async function OldCategoryPage({ params }: { params: Promise<{ month: string; category: string }> }) {
  const { month, category } = await params
  if (!isMonth(month) || !(await loadCategories()).fromSlug(category)) notFound()
  permanentRedirect(spendingHref(month, category))
}
