import { execFileSync } from "node:child_process"
import path from "node:path"

/** Start (or reuse) the throwaway test Postgres and rebuild its schema template, once per run. */
export default function setup() {
  const repo = path.resolve(__dirname, "..", "..")
  const url = execFileSync("bash", ["-c", 'source scripts/test-postgres.sh && printf %s "$FINANCE_TEST_DATABASE_URL"'], { cwd: repo, encoding: "utf8" })
  process.env.FINANCE_TEST_DATABASE_URL = url
  execFileSync(path.join(repo, ".venv", "bin", "python"), [path.join(repo, "tests", "pgsetup.py")], { cwd: repo, env: { ...process.env } })
}
