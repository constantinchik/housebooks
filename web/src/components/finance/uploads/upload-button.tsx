import Link from "next/link"
import { Upload } from "lucide-react"
import { iconOnPhones } from "@/components/finance/page-heading"
import { Button } from "@/components/ui/button"

/** Goes to the Uploads page; from an account's page, files dropped there go to that account. */
export function UploadButton({ account }: { account?: string }) {
  return (
    <Button asChild size="sm" className={iconOnPhones}>
      <Link href={`/statements/uploads${account ? `?account=${encodeURIComponent(account)}` : ""}`}><Upload aria-hidden /><span className="max-sm:sr-only">Upload</span></Link>
    </Button>
  )
}
