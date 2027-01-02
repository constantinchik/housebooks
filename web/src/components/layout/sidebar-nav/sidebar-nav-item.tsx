import * as React from "react"

import {
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubItem,
} from "@/components/ui/sidebar"
import Link from "next/link"

export type TSidebarMenuItem = {
  title: string
  url: string
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>
  subItems?: TSidebarMenuItem[]
  /** Things waiting there: a count over the icon, so the collapsed rail shows it too. `label` says it in words. */
  badge?: { count: number; label: string }
}

export type SidebarMenuItemProps = {
  item: TSidebarMenuItem
  currentUrl: string
  activeUrl: string | undefined
  onSelected: () => void
}
export const SidebarNavItem = ({
  item,
  currentUrl,
  activeUrl,
  onSelected,
}: SidebarMenuItemProps) => {
  const label = item.badge ? `${item.title}, ${item.badge.label}` : item.title
  return (
    <SidebarMenuItem key={item.title}>
      <SidebarMenuButton
        asChild
        isActive={activeUrl === item.url}
        tooltip={label}
      >
        <Link
          href={item.url}
          className="relative"
          aria-label={label}
          aria-current={currentUrl === item.url ? "page" : undefined}
          onClick={onSelected}
        >
          <item.icon aria-hidden="true" className="h-5 w-5" />
          {item.badge ? (
            <span aria-hidden="true" className="absolute top-[5px] left-[21px] flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-0.5 text-[10px] leading-none font-semibold text-warning-foreground tabular-nums">
              {item.badge.count > 99 ? "99+" : item.badge.count}
            </span>
          ) : null}
          <span data-sidebar-label>{item.title}</span>
        </Link>
      </SidebarMenuButton>
      {item.subItems && (
        <SidebarMenuSub>
          {item.subItems.map((subItem) => (
            <SidebarMenuSubItem key={subItem.title}>
              <SidebarMenuButton
                asChild
                isActive={activeUrl === subItem.url}
                tooltip={subItem.title}
              >
                <Link
                  href={subItem.url}
                  aria-label={subItem.title}
                  aria-current={currentUrl === subItem.url ? "page" : undefined}
                  onClick={onSelected}
                >
                  <subItem.icon aria-hidden="true" className="h-5 w-5" />
                  <span data-sidebar-label>{subItem.title}</span>
                </Link>
              </SidebarMenuButton>
            </SidebarMenuSubItem>
          ))}
        </SidebarMenuSub>
      )}
    </SidebarMenuItem>
  )
}
