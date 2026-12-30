import Link from "next/link"
import { PageHeading } from "@/components/finance/page-heading"

export default function NotFound() {
  return (
    <PageHeading title="Not in the ledger" total={<Link href="/" className="text-link hover:underline">Go to Spending</Link>} />
  )
}
