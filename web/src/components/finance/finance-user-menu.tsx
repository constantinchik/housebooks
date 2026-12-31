"use client"

import { useCallback, useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { ChevronUp, LogOut, Settings, Shield, UserRound } from "lucide-react"
import { DropdownMenu } from "radix-ui"
import { useSidebar } from "@/components/ui/sidebar"
import type { AuthConfig } from "@/lib/finance/auth"
import { ActionWarning } from "./action-warning"
import { SignOutDialog } from "./sign-in/sign-out"

const menuItem = "flex min-h-11 cursor-pointer items-center gap-2 rounded-sm px-2.5 text-sm outline-none focus:bg-accent focus:text-accent-foreground"

export function FinanceUserMenu({ signIn, signOutEverything, name, admin, waiting, backupWarning, gmailWarning }: { /** How people sign in; with "off" there is nothing to sign out of. */ signIn: AuthConfig["mode"]; /** Sign out ends the Authentik session too. */ signOutEverything: boolean; name: string; admin: boolean; waiting: number; backupWarning: string | null; gmailWarning: string | null }) {
  const pathname = usePathname() ?? ""
  const { isMobile, open, setOpenMobile } = useSidebar()
  const [drawer, setDrawer] = useState<HTMLElement | null>(null)
  const [leaving, setLeaving] = useState(false)
  const canSignOut = signIn !== "off"
  const triggerRef = useCallback((element: HTMLButtonElement | null) => {
    setDrawer(element?.closest<HTMLElement>("[data-mobile=true]") ?? null)
  }, [])
  const adminWarning = admin ? backupWarning ?? (waiting ? `${waiting} waiting to join` : null) : null
  const hasWarning = Boolean(gmailWarning || adminWarning)
  const expanded = isMobile || open
  const active = /^\/(settings|admin)(\/|$)/.test(pathname)
  const closeDrawer = () => setOpenMobile(false)

  const avatar = (
    <>
      <span className="relative flex size-8 shrink-0 items-center justify-center rounded-full bg-sidebar-accent">
        <UserRound className="size-5" aria-hidden />
        {hasWarning ? <span className="absolute -top-1 -right-1 flex rounded-full bg-sidebar" aria-hidden><ActionWarning label="Action needed" /></span> : null}
      </span>
      {expanded ? <>
        <span className="sidebar-account-identity wrap-anywhere font-medium">{name}</span>
        {admin || canSignOut ? <ChevronUp className="size-4 shrink-0" aria-hidden /> : <Settings className="size-4 shrink-0" aria-hidden />}
      </> : null}
    </>
  )

  // Without Admin and Sign out, a menu would hold Settings alone, so the button goes there itself.
  if (!admin && !canSignOut) {
    return (
      <Link href="/settings" onClick={closeDrawer} className="sidebar-footer-control sidebar-account-trigger cursor-pointer"
        data-active={active} aria-label={`Settings for ${name}${hasWarning ? `, ${gmailWarning}` : ""}`}>
        {avatar}
      </Link>
    )
  }

  return (
    <>
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger asChild>
          <button ref={triggerRef} type="button" className="sidebar-footer-control sidebar-account-trigger cursor-pointer"
            data-active={active} aria-label={`Account menu for ${name}${hasWarning ? ", action needed" : ""}`}>
            {avatar}
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal container={drawer}>
          <DropdownMenu.Content side={isMobile ? "top" : "right"} align={isMobile ? "start" : "end"} sideOffset={8} collisionPadding={8}
            className="z-50 min-w-48 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg">
            <DropdownMenu.Item asChild className={menuItem} onSelect={closeDrawer}>
              <Link href="/settings"><Settings className="size-4 shrink-0" aria-hidden />Settings
                {gmailWarning ? <ActionWarning label={gmailWarning} className="ml-auto" /> : null}
              </Link>
            </DropdownMenu.Item>
            {admin ? <DropdownMenu.Item asChild className={menuItem} onSelect={closeDrawer}>
              <Link href={backupWarning ? "/admin/backups" : "/admin"}><Shield className="size-4 shrink-0" aria-hidden />Admin
                {adminWarning ? <ActionWarning label={adminWarning} className="ml-auto" /> : null}
              </Link>
            </DropdownMenu.Item> : null}
            {canSignOut ? <DropdownMenu.Item className={menuItem} onSelect={() => setLeaving(true)}>
              <LogOut className="size-4 shrink-0" aria-hidden />Sign out
            </DropdownMenu.Item> : null}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      {/* Outside the menu, which closes when the question opens. */}
      {canSignOut ? <SignOutDialog password={signIn === "password"} everything={signOutEverything} open={leaving} onOpenChange={setLeaving} /> : null}
    </>
  )
}
