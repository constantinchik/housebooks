"use client"

import { createContext, useContext, useMemo } from "react"
import { TypeTile } from "@/components/finance/marks"
import { brandIndex, findBrand, type Brand, type BrandIndex, type BrandSetting } from "@/lib/finance/brands"
import type { TypeChoice } from "@/lib/finance/categories"
import { cn } from "@/lib/utils"

const Brands = createContext<BrandIndex>(brandIndex())

/** The household's own logos and colours over the built-in ones (Admin → Brands). */
export function BrandsProvider({ settings, children }: { settings: BrandSetting[]; children: React.ReactNode }) {
  return <Brands.Provider value={useMemo(() => brandIndex(settings), [settings])}>{children}</Brands.Provider>
}

/** The brand a shop belongs to, unless its logo is turned off. */
export function useBrand(...names: (string | null | undefined)[]): Brand | undefined {
  const brand = findBrand(useContext(Brands), ...names)
  return brand?.hidden ? undefined : brand
}

/** A brand's logo as a small tile; without one, what its shops sell on its colour. Decorative: the shop's name always stands beside it. */
export function BrandTile({ brand, type, className }: { brand: Pick<Brand, "color" | "src">; type?: TypeChoice; className?: string }) {
  if (!brand.src) return <TypeTile type={type} color={brand.color} className={className} />
  // eslint-disable-next-line @next/next/no-img-element -- a small tile, already at its size; behind the sign-in
  return <img src={brand.src} alt="" loading="lazy" decoding="async" className={cn("size-6 shrink-0 rounded-[22%] bg-white object-cover outline-1 -outline-offset-1 outline-black/10 dark:outline-white/15", className)} />
}

/** The logo of the shop called `name`, or known by its statement `text`. A shop without one shows the icon of what was bought there (`type`). */
export function BrandMark({ name, text, type, className }: { name: string | null | undefined; text?: string | null; type?: TypeChoice; className?: string }) {
  const brand = useBrand(name, text)
  if (brand) return <BrandTile brand={brand} type={type} className={className} />
  return name ? <TypeTile type={type} className={className} /> : null
}

/** A bar in its brand's colour, kept apart from the card behind it in both themes (many brands are black, some white). */
export function BrandBar({ name, color, width }: { name: string; color: string; width: string }) {
  const brand = useBrand(name)
  return <div className={cn("h-full rounded-full", brand ? "bg-[oklch(from_var(--brand)_clamp(0.35,l,0.72)_c_h)] dark:bg-[oklch(from_var(--brand)_max(l,0.62)_c_h)]" : "bg-(--brand)")} style={{ width, "--brand": brand?.color ?? color } as React.CSSProperties} />
}
