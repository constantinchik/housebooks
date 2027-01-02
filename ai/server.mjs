// finance-ai: runs Codex on the owner's ChatGPT plan for finance-api, and nothing else.
// It has no ledger, no files and no other secrets, and Codex itself gets no shell, web or tools here:
// statements are untrusted text, so a planted instruction has nothing to reach.
//   GET  /health            the process is up (no auth)
//   GET  /status            {connected, login: {url, code, expires_at} | null}
//   POST /login             start a device sign-in; the admin enters the code on OpenAI's page
//   POST /logout            forget the sign-in
//   POST /ask               {prompt, schema, images?: [base64 png], small?: use the small model, model?: use this one, effort?: low|medium|high} -> {result} | {error, message}
import { spawn } from "node:child_process"
import { timingSafeEqual } from "node:crypto"
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises"
import { readFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import path from "node:path"

const CODEX = process.env.CODEX_BIN || "codex"
const MODEL = process.env.FINANCE_AI_MODEL || "gpt-6-sol"
const SMALL_MODEL = process.env.FINANCE_AI_SMALL_MODEL || "gpt-6-luna"
const EFFORT = process.env.FINANCE_AI_EFFORT || "low"
const TIMEOUT_MS = 600_000, LOGIN_MS = 15 * 60_000, MAX_BODY = 40 * 1024 * 1024
const TOKEN = readFileSync(process.env.FINANCE_AI_TOKEN_FILE, "utf8").trim()
if (TOKEN.length < 32) throw new Error("FINANCE_AI_TOKEN_FILE needs at least 32 characters")

const OFF = ["shell_tool", "unified_exec", "apps", "plugins", "browser_use", "computer_use", "image_generation", "multi_agent", "goals", "hooks", "in_app_browser"]
let login = null

function run(args, { input = "", timeout = 20_000 } = {}) {
  return new Promise((resolve) => {
    const child = spawn(CODEX, args, { stdio: ["pipe", "pipe", "pipe"] })
    let out = "", err = ""
    const timer = setTimeout(() => child.kill("SIGKILL"), timeout)
    child.stdout.on("data", (d) => { out += d })
    child.stderr.on("data", (d) => { err += d })
    child.on("error", (e) => { clearTimeout(timer); resolve({ code: -1, out, err: String(e) }) })
    child.on("close", (code) => { clearTimeout(timer); resolve({ code, out, err }) })
    child.stdin.on("error", () => {})
    child.stdin.end(input)
  })
}

async function connected() {
  const { code, out, err } = await run(["login", "status"])
  return code === 0 && /logged in/i.test(out + err) && !/not logged in/i.test(out + err)
}

function publicLogin() {
  return login?.code ? { url: login.url, code: login.code, expires_at: login.expires_at } : null
}

/** Starts the device sign-in and answers once OpenAI's link and code are known. */
function startLogin() {
  if (login?.code) return Promise.resolve(publicLogin())
  login?.child.kill("SIGKILL")
  return new Promise((resolve, reject) => {
    const child = spawn(CODEX, ["login", "--device-auth"], { stdio: ["ignore", "pipe", "pipe"] })
    const mine = { child, expires_at: new Date(Date.now() + LOGIN_MS).toISOString() }
    login = mine
    let text = ""
    const expire = setTimeout(() => child.kill("SIGKILL"), LOGIN_MS)
    const slow = setTimeout(() => { child.kill("SIGKILL"); reject(new Error("no code")) }, 20_000)
    const read = (d) => {
      text += String(d).replace(/\x1b\[[0-9;]*m/g, "")
      const url = /https:\/\/auth\.openai\.com\/\S+/.exec(text), code = /\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b/.exec(text)
      if (url && code && !mine.code) {
        mine.url = url[0]; mine.code = code[0]
        clearTimeout(slow)
        resolve(publicLogin())
      }
    }
    child.stdout.on("data", read)
    child.stderr.on("data", read)
    child.on("error", reject)
    child.on("close", () => { clearTimeout(expire); clearTimeout(slow); if (login === mine) login = null; reject(new Error("sign-in ended")) })
  })
}

function classify(text) {
  if (/usage limit|rate.?limit|quota|too many requests|\b429\b/i.test(text)) return "limit"
  if (/not logged in|log ?in again|unauthorized|\b401\b|refresh token|sign in/i.test(text)) return "not_connected"
  return "failed"
}

async function ask({ prompt, schema, images = [], small = false, model: chosen, effort: wanted }) {
  const model = typeof chosen === "string" && /^[a-z0-9][A-Za-z0-9._-]{1,59}$/.test(chosen) ? chosen : small === true ? SMALL_MODEL : MODEL
  const effort = ["low", "medium", "high"].includes(wanted) ? wanted : EFFORT
  if (typeof prompt !== "string" || !prompt || typeof schema !== "object" || !Array.isArray(images)) return { error: "failed", message: "bad request" }
  if (!(await connected())) return { error: "not_connected", message: "ChatGPT is not connected" }
  const dir = await mkdtemp(path.join(tmpdir(), "ask-"))
  try {
    await writeFile(path.join(dir, "schema.json"), JSON.stringify(schema))
    const files = []
    for (const [i, data] of images.entries()) {
      files.push(path.join(dir, `page-${i + 1}.png`))
      await writeFile(files.at(-1), Buffer.from(data, "base64"))
    }
    const { code, out, err } = await run([
      "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only", "--cd", dir, "--json",
      ...OFF.flatMap((name) => ["--disable", name]), "-c", 'web_search="disabled"', "-c", `model_reasoning_effort="${effort}"`, "--model", model,
      "--output-schema", path.join(dir, "schema.json"), "--output-last-message", path.join(dir, "answer.json"),
      ...files.flatMap((f) => ["--image", f]), "-",
    ], { input: prompt, timeout: TIMEOUT_MS })
    if (code !== 0) {
      const reasons = out.split("\n").filter((l) => /"type":"(error|turn\.failed)"/.test(l)).join(" ") || err.slice(-2000)
      return { error: classify(reasons), message: `Codex stopped (${code})` } // never echo what it was reading
    }
    return { result: JSON.parse(await readFile(path.join(dir, "answer.json"), "utf8")), model }
  } catch {
    return { error: "failed", message: "The answer could not be read" }
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
}

function authorized(request) {
  const given = Buffer.from(String(request.headers.authorization || "")), wanted = Buffer.from(`Bearer ${TOKEN}`)
  return given.length === wanted.length && timingSafeEqual(given, wanted)
}

async function body(request) {
  const parts = []
  let size = 0
  for await (const part of request) {
    size += part.length
    if (size > MAX_BODY) throw new Error("too large")
    parts.push(part)
  }
  return parts.length ? JSON.parse(Buffer.concat(parts).toString("utf8")) : {}
}

// One question at a time per model: a long statement never holds up a quick one, and the plan's limits are shared by two at most.
const queues = { large: Promise.resolve(), small: Promise.resolve() }
const server = createServer(async (request, response) => {
  const send = (status, value) => { response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" }); response.end(JSON.stringify(value)) }
  const route = `${request.method} ${request.url}`
  if (route === "GET /health") return send(200, { status: "ok" })
  if (!authorized(request)) return send(401, { error: "unauthorized" })
  try {
    if (route === "GET /status") return send(200, { connected: await connected(), login: publicLogin(), model: MODEL, small_model: SMALL_MODEL })
    if (route === "POST /login") return send(200, await startLogin())
    if (route === "POST /logout") { login?.child.kill("SIGKILL"); await run(["logout"]); return send(200, { connected: await connected() }) }
    if (route === "POST /ask") {
      const input = await body(request)
      const lane = input.small === true ? "small" : "large"
      const answer = queues[lane].then(() => ask(input))
      queues[lane] = answer.catch(() => {})
      return send(200, await answer)
    }
    send(404, { error: "not found" })
  } catch {
    send(502, { error: "failed", message: "The AI service had a problem" })
  }
})
server.requestTimeout = 0
server.listen(Number(process.env.PORT || 8080), process.env.HOST || "0.0.0.0")
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => { login?.child.kill("SIGKILL"); server.close(() => process.exit(0)); setTimeout(() => process.exit(0), 3000) })
