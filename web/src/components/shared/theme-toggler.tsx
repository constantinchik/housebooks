"use client"

import * as React from "react"
import { Moon, Sun } from "lucide-react"
import { useTheme } from "next-themes"

import { Button } from "@/components/ui/button"

export function ThemeToggler({ sidebar = false }: { sidebar?: boolean }) {
  const { theme, setTheme } = useTheme()

  function toggleTheme(): void {
    const newTheme =
      theme === "light"
        ? "dark"
        : theme === "dark"
          ? "light"
          : window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "light"
            : "dark"
    setTheme(newTheme)
  }

  return (
    <Button
      variant={sidebar ? "ghost" : "outline"}
      size={sidebar ? "default" : "icon"}
      aria-label="Toggle theme"
      className={
        sidebar ? "sidebar-footer-control sidebar-theme-toggle" : "relative"
      }
      onClick={() => toggleTheme()}
    >
      <span
        className="relative flex size-5 shrink-0 items-center justify-center"
        aria-hidden="true"
      >
        <Sun className="size-5 rotate-0 scale-100 transition-all dark:-rotate-90 dark:scale-0" />
        <Moon className="absolute size-5 rotate-90 scale-0 transition-all dark:rotate-0 dark:scale-100" />
      </span>
      {sidebar ? (
        <span data-sidebar-label>Theme</span>
      ) : (
        <span className="sr-only">Toggle theme</span>
      )}
    </Button>
  )
}
