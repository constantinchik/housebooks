"use client"

import { setHome, type Home } from "@/lib/finance/home"

/** Tells the browser which currency is the household's main one, before anything inside formats an amount. */
export function HouseholdMoney({ home, children }: { home: Home; children: React.ReactNode }) {
  setHome(home)
  return children
}
