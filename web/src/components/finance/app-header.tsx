import { cookies } from "next/headers"
import { Tip } from "@/components/finance/tip"
import { Database } from "lucide-react"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarProvider,
} from "@/components/ui/sidebar"
import { readSidebarPinned, SIDEBAR_COOKIE_NAME } from "@/components/ui/sidebar-state"
import { FinanceSidebarControls } from "./finance-sidebar-controls"
import { FinanceUserMenu } from "./finance-user-menu"
import { PageFrame } from "@/components/layout/page/page-frame"
import { ledgerUpdatedAt, withLedger } from "@/lib/finance/ledger"
import { home } from "@/lib/finance/home"
import { currentView, HOUSEHOLD } from "@/lib/finance/person-view"
import { viewerPerson, visiblePeople, type Person } from "@/lib/finance/scope"
import { currentViewer, signInMode, signedOut } from "@/lib/finance/session"
import { readAuthentikSignOut, readMe, type Me } from "@/lib/finance/household"
import { readBrandSettings } from "@/lib/finance/brand-settings"
import type { BrandSetting } from "@/lib/finance/brands"
import type { Category } from "@/lib/finance/categories"
import { readCategories } from "@/lib/finance/category-list"
import { BrandsProvider } from "./brand-mark"
import { CategoriesProvider } from "./category-marks"
import { HouseholdMoney } from "./household-money"
import { CanEditProvider } from "./can-edit"
import { TransactionEdits } from "./transactions/transaction-edits"
import { ConnectionSidebarNotice } from "./sign-in/connection-notice"
import { JoinScreen } from "./join-screen"
import { FinanceMenuItems } from "./nav"
import { PersonSwitcher, ViewingBanner } from "./person-switcher"

async function shellData(): Promise<{ when: string | null; people: Person[]; me: Me | null; username: string; brands: BrandSetting[]; categories: Category[]; signOutEverything: boolean }> {
  try {
    const viewer = await currentViewer()
    const { when, people, brands, categories, signOutEverything } = await withLedger(async (db) => {
      const self = await viewerPerson(db, viewer)
      return { when: await ledgerUpdatedAt(db), people: self ? await visiblePeople(db, self) : [], brands: await readBrandSettings(db), categories: await readCategories(db), signOutEverything: await readAuthentikSignOut(db) }
    })
    return { people, brands, categories, signOutEverything, me: await readMe(), username: viewer.name, when: when ? new Intl.DateTimeFormat("en-CA", { dateStyle: "medium", timeStyle: "short" }).format(when) : null }
  } catch {
    return { when: null, people: [], me: null, username: "", brands: [], categories: [], signOutEverything: false }
  }
}

/** The signed-in app shell: chrome sidebar (pinned state in a cookie) and a framed page. */
export async function AppShell({ children }: { children: React.ReactNode }) {
  if (await signedOut()) return children // only the pages that proxy.ts opens to everyone
  const [{ when, people, me, username, brands, categories, signOutEverything }, chosen] = await Promise.all([shellData(), currentView()])
  // Signed in, but not (or no longer) in the household: only the join page, and no page behind it runs.
  if (me && me.state !== "member") return <JoinScreen state={me.state} suggestedName={/^[0-9a-f-]{36}$/.test(username) ? "" : username} />
  const shared = people.slice(1)
  const other = shared.find((p) => p.id === chosen)
  const household = chosen === HOUSEHOLD && shared.length > 0
  const view = household ? HOUSEHOLD : other?.id ?? ""
  const pinned = readSidebarPinned((await cookies()).get(SIDEBAR_COOKIE_NAME)?.value)
  return (
    <SidebarProvider chrome defaultOpen={pinned}>
      <Sidebar variant="sidebar" collapsible="icon">
        <FinanceSidebarControls />
        <SidebarContent>
          <SidebarGroup>
            <SidebarGroupLabel>Navigation</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                <FinanceMenuItems statements={me?.statements ?? 0} />
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        </SidebarContent>
        <SidebarFooter className="sidebar-account-footer" data-sidebar-no-toggle>
          {shared.length ? <PersonSwitcher view={view} options={[{ id: "", name: people[0].name }, ...shared.map((p) => ({ id: p.id, name: p.name })), { id: HOUSEHOLD, name: "Household" }]} /> : null}
          {when ? <Tip label={`Ledger updated ${when}`} side="right"><div className="sidebar-footer-control text-muted-foreground">
            <Database aria-hidden="true" className="size-5 shrink-0" />
            <span data-sidebar-label className="flex flex-col text-[11px] leading-4">
              <span>Ledger updated</span>
              <span>{when}</span>
            </span>
          </div></Tip> : null}
          <ConnectionSidebarNotice />
          <FinanceUserMenu signIn={signInMode()} signOutEverything={signOutEverything} name={people[0]?.name ?? "Your account"} admin={me?.admin ?? false} waiting={me?.waiting ?? 0} backupWarning={me?.backupWarning ?? null} gmailWarning={me?.gmailWarning ?? null} />
        </SidebarFooter>
      </Sidebar>
      <div className="sidebar-main flex min-w-0 flex-1 flex-col">
        {/* Full-width scroll area (scrollbar at the window edge); content stays 1120px wide, or 1920px on a page marked data-wide-page. */}
        <PageFrame contentClassName="overflow-x-hidden">
          <div data-page-content className="@container/page mx-auto min-h-full w-full max-w-[1120px] p-3 has-[[data-wide-page]]:max-w-[1920px] md:p-6">
            {view ? <ViewingBanner label={household ? "Household" : other!.name} readOnly={other?.level === "view"} /> : null}
            <HouseholdMoney home={home()}><CategoriesProvider categories={categories}><BrandsProvider settings={brands}><CanEditProvider value={other ? other.level === "edit" : true}><TransactionEdits>{children}</TransactionEdits></CanEditProvider></BrandsProvider></CategoriesProvider></HouseholdMoney>
          </div>
        </PageFrame>
      </div>
    </SidebarProvider>
  )
}
