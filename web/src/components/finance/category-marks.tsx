"use client"

import { createContext, useContext, useMemo } from "react"
import { AppWindow, Baby, Banknote, BedDouble, Bike, BookOpen, Briefcase, CalendarSync, Camera, Car, CircleAlert, CircleDashed, Coffee, Dumbbell, Fuel, Gamepad2, Gift, GraduationCap, Hammer, HandHeart, Handshake, HeartPulse, House, HousePlug, Landmark, Laptop, Lightbulb, Music, Palette, PartyPopper, PawPrint, Percent, PiggyBank, Pill, Plane, Receipt, Scissors, Shield, Shirt, ShoppingBasket, ShoppingCart, Smartphone, Sofa, Sprout, Stethoscope, Store, Tag, Ticket, TrainFront, TreePalm, Utensils, Wine, type LucideIcon } from "lucide-react"
import { KIND_ICONS } from "@/components/finance/kind-icons"
import { UNCATEGORIZED, bucketOf, categoryIndex, isSpendingKind, spendingOn, type Bucket, type Categories, type Category, type TypeChoice } from "@/lib/finance/categories"
import { colorOf } from "@/lib/finance/view"
import { cn } from "@/lib/utils"

const Context = createContext<Categories>(categoryIndex([]))

/** The categories for every component below, and a colour variable for each (`colorOf`). */
export function CategoriesProvider({ categories, children }: { categories: Category[]; children: React.ReactNode }) {
  return (
    <Context.Provider value={useMemo(() => categoryIndex(categories), [categories])}>
      {/* On every element that sets the palette, so a colour follows the theme. */}
      <style>{`:root,.dark,.light{${categories.map((c) => `--category-${c.id}:var(--series-${c.color});`).join("")}}`}</style>
      {children}
    </Context.Provider>
  )
}

export const useCategories = () => useContext(Context)

/** By the name kept in the ledger; a tag for one this version doesn't know. */
const ICONS: Record<string, LucideIcon> = {
  [UNCATEGORIZED]: CircleAlert,
  "house-plug": HousePlug, utensils: Utensils, "shopping-cart": ShoppingCart, "app-window": AppWindow, "party-popper": PartyPopper, plane: Plane, "hand-heart": HandHeart,
  "calendar-sync": CalendarSync, car: Car, "heart-pulse": HeartPulse, percent: Percent, handshake: Handshake, banknote: Banknote,
  "shopping-basket": ShoppingBasket, coffee: Coffee, wine: Wine, house: House, lightbulb: Lightbulb, sofa: Sofa, hammer: Hammer,
  shirt: Shirt, gift: Gift, baby: Baby, "paw-print": PawPrint, "graduation-cap": GraduationCap, "book-open": BookOpen, briefcase: Briefcase,
  laptop: Laptop, smartphone: Smartphone, "gamepad-2": Gamepad2, music: Music, ticket: Ticket, camera: Camera, palette: Palette,
  dumbbell: Dumbbell, bike: Bike, "train-front": TrainFront, fuel: Fuel, "bed-double": BedDouble, "tree-palm": TreePalm, pill: Pill,
  stethoscope: Stethoscope, scissors: Scissors, sprout: Sprout, shield: Shield, landmark: Landmark, receipt: Receipt, "piggy-bank": PiggyBank,
  tag: Tag,
}
/** What a category can choose from. */
export const CATEGORY_ICONS = Object.entries(ICONS).filter(([name]) => name !== UNCATEGORIZED)

/** A category's name, where a server component has no other need of the list. */
export function CategoryName({ bucket }: { bucket: Bucket }) {
  return <>{useCategories().name(bucket)}</>
}

export function TypeLabel(type: TypeChoice) {
  return <>{useCategories().typeLabel(type)}</>
}

/**
 * What a transaction is, as a tile in the category's colour; stands in for a shop's missing logo. Grey when it isn't
 * spending; a shop when nothing is known. `color` replaces the category's colour.
 */
export function TypeTile({ type, color, className }: { type?: TypeChoice; color?: string; className?: string }) {
  const bucket = type && isSpendingKind(type.kind) ? bucketOf(type.category) : undefined
  const icon = useCategories().get(bucket ?? "")?.icon
  const Icon = bucket ? (ICONS[icon ?? bucket] ?? Tag) : type ? (KIND_ICONS[type.kind] ?? CircleDashed) : Store
  const fill = color ?? (bucket && colorOf(bucket))
  return (
    <span aria-hidden style={fill ? { "--fill": fill } as React.CSSProperties : undefined}
      // The lighter colours are deepened, so the white icon stands out on every one.
      className={cn("grid size-6 shrink-0 place-items-center rounded-[22%]", fill ? "bg-[oklch(from_var(--fill)_min(l,0.62)_c_h)] text-white" : "bg-muted text-muted-foreground", className)}>
      <Icon className="size-[60%]" />
    </span>
  )
}

/** A category in a chart's list, axis, legend or tooltip. */
export function CategoryTile({ bucket, className }: { bucket: Bucket; className?: string }) {
  return <TypeTile type={spendingOn(bucket)} className={className} />
}

const isBucket = (categories: Categories, id: string) => id === UNCATEGORIZED || Boolean(categories.get(id))

/** For chart data, which knows a category by its key. Nothing for keys that aren't categories. */
export function CategoryKeyTile({ id, className }: { id: string; className?: string }) {
  return isBucket(useCategories(), id) ? <CategoryTile bucket={id} className={className} /> : null
}

/** The bare white icon inside a chart's own colour, centred on a point of its drawing. */
export function CategoryGlyph({ id, x, y, size }: { id: string; x: number; y: number; size: number }) {
  const categories = useCategories()
  const Icon = ICONS[categories.get(id)?.icon ?? id] ?? Tag
  return isBucket(categories, id) ? <Icon x={x - size / 2} y={y - size / 2} width={size} height={size} color="#fff" className="pointer-events-none" aria-hidden /> : null
}
