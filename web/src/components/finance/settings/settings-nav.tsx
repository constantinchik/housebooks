"use client"

import { Landmark, ListChecks, Mail, PiggyBank, Share2, UserRound, Wallet } from "lucide-react"
import { SectionNav } from "../section-nav"

export function SettingsNav({ connections, gmailWarning }: { connections: boolean; gmailWarning: string | null }) {
  return <SectionNav label="Settings sections" sections={[
    { href: "/settings/account", title: "Your account", icon: UserRound },
    { href: "/settings/accounts", title: "Accounts", icon: Landmark },
    { href: "/settings/holdings", title: "Private holdings", icon: PiggyBank },
    { href: "/settings/rules", title: "Rules", icon: ListChecks },
    { href: "/settings/net-worth", title: "Net Worth", icon: Wallet },
    ...(connections ? [{ href: "/settings/connections", title: "Connections", icon: Mail, warning: gmailWarning }] : []),
    { href: "/settings/sharing", title: "Sharing", icon: Share2 },
  ]} />
}
