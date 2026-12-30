import { redirect } from "next/navigation"

/** Rules moved into Settings. */
export default function RulesPage() {
  redirect("/settings/rules")
}
