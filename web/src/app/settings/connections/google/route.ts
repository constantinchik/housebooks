import { redirect } from "next/navigation"
import { financeApi } from "@/lib/finance/finance-api"
import { currentViewer } from "@/lib/finance/session"

export const dynamic = "force-dynamic"

/** Google sends the person back here. finance-api matches the state to this signed-in person and stores the token. */
export async function GET(request: Request) {
  const viewer = await currentViewer()
  const query = new URL(request.url).searchParams
  if (query.get("error")) redirect("/settings/connections?google=declined")
  const result = await financeApi("/google/finish", { code: query.get("code"), state: query.get("state"), actor: viewer.name })
  redirect(`/settings/connections?google=${result.ok ? "connected" : /tick the Gmail box/.test(result.error) ? "scope" : /Gmail API/.test(result.error) ? "api" : "failed"}`)
}
