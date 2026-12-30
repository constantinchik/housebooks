import { AddRule, ApplyRules, RulesList } from "@/components/finance/settings/rules-list"
import Link from "next/link"
import { ListOrdered, ListRestart, UserRound } from "lucide-react"
import { iconOnPhones } from "@/components/finance/page-heading"
import { Button } from "@/components/ui/button"
import { HintRows } from "@/components/finance/hint-rows"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function RulesSettingsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { edit } = await searchParams
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  const { person, rules, accounts: all } = loaded.data
  const accounts = all.map((a) => ({ id: a.id, name: a.look?.displayName ?? a.name }))
  const sha256 = rules?.sha256 ?? ""
  return (
    <>
      <SectionTitle title={`Rules${rules?.rules.length ? ` (${rules.rules.length})` : ""}`} action={<div className="ml-auto flex gap-2"><Button size="sm" variant="outline" className={iconOnPhones} asChild><Link href="/settings/rules/check"><ListRestart aria-hidden /><span className="max-sm:sr-only">Check a category</span></Link></Button>{rules?.rules.length ? <ApplyRules personId={person.id} /> : null}<AddRule personId={person.id} sha256={sha256} accounts={accounts} /></div>}>
<HintRows rows={[
        { mark: <ListOrdered />, term: "First match", text: "wins" },
        { mark: <UserRound />, term: "Your accounts", text: "only" },
      ]} /></SectionTitle>
      <RulesList personId={person.id} rules={rules?.rules ?? []} sha256={sha256} accounts={accounts} edit={typeof edit === "string" && /^\d{1,5}$/.test(edit) ? Number(edit) : undefined} />
    </>
  )
}
