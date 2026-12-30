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
  return (
    <SidebarMenuItem key={item.title}>
      <SidebarMenuButton
        asChild
        isActive={activeUrl === item.url}
        tooltip={item.title}
      >
        <Link
          href={item.url}
          aria-label={item.title}
          aria-current={currentUrl === item.url ? "page" : undefined}
          onClick={onSelected}
        >
          <item.icon aria-hidden="true" className="h-5 w-5" />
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
