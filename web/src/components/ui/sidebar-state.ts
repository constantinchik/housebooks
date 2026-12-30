export const SIDEBAR_COOKIE_NAME = "sidebar_state"
export const SIDEBAR_COOKIE_MAX_AGE = 60 * 60 * 24 * 7

/** Only an explicit unpin overrides the pinned desktop default. */
export function readSidebarPinned(value: string | undefined): boolean {
  return value !== "false"
}

export function isSidebarRouteActive(pathname: string, href: string): boolean {
  return pathname === href || (href !== "/" && pathname.startsWith(`${href}/`))
}

/** Select the longest matching link in the permission-filtered, two-level menu. */
export function getSidebarActiveUrl(
  pathname: string,
  items: readonly {
    url: string
    subItems?: readonly { url: string }[]
  }[]
): string | undefined {
  let activeUrl: string | undefined

  // Match the links actually rendered by SidebarNavItem, not hidden descendants.
  for (const item of items.flatMap((item) => [
    item,
    ...(item.subItems ?? []),
  ])) {
    if (
      isSidebarRouteActive(pathname, item.url) &&
      (activeUrl === undefined || item.url.length > activeUrl.length)
    ) {
      activeUrl = item.url
    }
  }

  return activeUrl
}
