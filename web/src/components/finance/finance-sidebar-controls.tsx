"use client"

import { Tip } from "@/components/finance/tip"
import { Button } from "@/components/ui/button"
import { SidebarHeader, useSidebar } from "@/components/ui/sidebar"
import { ThemeToggler } from "@/components/shared/theme-toggler"
import { FinanceBrandMark } from "./finance-brand-mark"

/** The SidebarNavControls layout and behaviour, with the Finance mark and wordmark. */
export function FinanceSidebarControls() {
  const { isMobile, open, openMobile, toggleSidebar } = useSidebar()
  const expanded = isMobile ? openMobile : open
  const label = isMobile ? "Close sidebar" : open ? "Collapse sidebar" : "Expand sidebar"

  return (
    <SidebarHeader className="sidebar-nav-header">
      <Tip label={`${label} (⌘/Ctrl+B)`} side="right">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="sidebar-brand-toggle size-11 shrink-0"
          onClick={toggleSidebar}
          aria-label={label}
          aria-expanded={expanded}
        >
          <FinanceBrandMark expanded={expanded} />
        </Button>
      </Tip>
      <button
        type="button"
        onClick={toggleSidebar}
        aria-label={`${label} — Housebooks`}
        aria-expanded={expanded}
        aria-hidden={!expanded}
        tabIndex={expanded ? undefined : -1}
        data-sidebar-label
        className="sidebar-nav-brand h-11 cursor-pointer rounded-md px-1 text-left"
      >
        Housebooks
      </button>
      <div className="sidebar-header-theme" data-sidebar-no-toggle>
        <ThemeToggler />
      </div>
    </SidebarHeader>
  )
}
