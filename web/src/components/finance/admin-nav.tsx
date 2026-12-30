"use client"

import { DatabaseBackup, Plug, Server, Store, Tags, Users } from "lucide-react"
import { SectionNav } from "./section-nav"

export function AdminNav({ waiting, backupWarning }: { waiting: number; backupWarning: string | null }) {
  return <SectionNav label="Admin sections" sections={[
    { href: "/admin/people", title: "People", icon: Users, count: waiting },
    { href: "/admin/connections", title: "Connections", icon: Plug },
    { href: "/admin/categories", title: "Categories", icon: Tags },
    { href: "/admin/brands", title: "Brands", icon: Store },
    { href: "/admin/backups", title: "Backups", icon: DatabaseBackup, warning: backupWarning },
    { href: "/admin/server", title: "Server", icon: Server },
  ]} />
}
