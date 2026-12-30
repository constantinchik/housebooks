/** The JSON file Google Cloud offers after creating a client. */
export function readClientFile(text: string, returnAddress: string): { id?: string; secret?: string; problem?: string } {
  let data: { web?: Record<string, unknown>; installed?: unknown }
  try {
    data = JSON.parse(text) ?? {}
  } catch {
    return { problem: "This isn’t the JSON file from Google. Choose “Download JSON” beside the client." }
  }
  if (data.installed) return { problem: "This client has the type “Desktop app”. Create one of the type “Web application”." }
  const { client_id: id, client_secret: secret, redirect_uris: uris } = data.web ?? {}
  if (typeof id !== "string" || typeof secret !== "string") return { problem: "This file has no client ID and secret. Choose “Download JSON” right after creating the client." }
  if (!Array.isArray(uris) || !uris.includes(returnAddress)) return { id, secret, problem: "Filled in, but this client doesn’t have the redirect URI from step 5 yet. Add it in Google Cloud, or connecting Gmail will fail." }
  return { id, secret }
}
