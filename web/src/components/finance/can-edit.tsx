"use client"

import { createContext, useContext } from "react"

const CanEdit = createContext(true)

/** False while the pages show someone who shared view-only access, so their edit controls stay hidden (finance-api refuses them anyway). */
export function CanEditProvider({ value, children }: { value: boolean; children: React.ReactNode }) {
  return <CanEdit.Provider value={value}>{children}</CanEdit.Provider>
}

export function useCanEdit(): boolean {
  return useContext(CanEdit)
}

/** Shows its children only when the data in view may be changed. */
export function IfCanEdit({ children }: { children: React.ReactNode }) {
  return useCanEdit() ? children : null
}
