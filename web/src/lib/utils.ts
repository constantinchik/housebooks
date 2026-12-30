import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const nameAbbreviation = (name?: string | null) => {
  return (name || "?")
    ?.split(" ")
    .filter((i) => i)
    .map((i) => i[0])
    .slice(0, 2)
}
