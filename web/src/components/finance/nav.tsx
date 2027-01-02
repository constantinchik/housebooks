"use client"

import { usePathname } from "next/navigation"
import { ChartColumn, FileText, Folders, Landmark, Package, ReceiptText, Wallet } from "lucide-react"
import { useSidebar } from "@/components/ui/sidebar"
import { getSidebarActiveUrl } from "@/components/ui/sidebar-state"
import { SidebarNavItem, type TSidebarMenuItem } from "@/components/layout/sidebar-nav/sidebar-nav-item"

const ITEMS: TSidebarMenuItem[] = [
  { title: "Spending", url: "/", icon: ChartColumn },
  { title: "Net Worth", url: "/net-worth", icon: Wallet },
  { title: "Statements", url: "/statements", icon: FileText },
  { title: "Accounts", url: "/accounts", icon: Landmark },
  { title: "Transactions", url: "/transactions", icon: ReceiptText },
  { title: "Inventory", url: "/inventory", icon: Package },
  { title: "Groups", url: "/groups", icon: Folders },
]

/** The sidebar items. Spending owns "/" and everything under /spending. */
export function FinanceMenuItems({ statements }: { statements: number }) {
  const pathname = usePathname() ?? "/"
  const { setOpenMobile } = useSidebar()
  const activeUrl = pathname.startsWith("/spending") ? "/" : getSidebarActiveUrl(pathname, ITEMS)
  return (
    <>
      {ITEMS.map((item) => (
        <SidebarNavItem key={item.title} item={item.title === "Statements" && statements ? { ...item, badge: { count: statements, label: `${statements} to review` } } : item} currentUrl={pathname} activeUrl={activeUrl} onSelected={() => setOpenMobile(false)} />
      ))}
    </>
  )
}
