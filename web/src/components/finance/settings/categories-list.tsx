"use client"

import { startTransition, useState, useTransition } from "react"
import Link from "next/link"
import { ArrowDown, ArrowUp, ListRestart, PencilLine, Plus, Undo2 } from "lucide-react"
import { moveCategory, restoreCategory, saveCategory, type ActionResult } from "@/app/admin/categories/actions"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { CATEGORY_ICONS, CategoryTile, useCategories } from "@/components/finance/category-marks"
import { Tip } from "@/components/finance/tip"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import type { Category } from "@/lib/finance/categories"
import { cn } from "@/lib/utils"
import { RemoveCategory } from "./category-removal"
import { checkHref } from "./category-check"
import { Field, Status, useSaved } from "./form-bits"

/** The palette's slots; the one after them is spending without a category. */
const COLORS = Array.from({ length: 13 }, (_, i) => i + 1)
const fill = (color: number) => ({ "--fill": `var(--series-${color})` }) as React.CSSProperties
// As on the tiles: the lighter colours are deepened, so the white icon stands out.
const deep = "bg-[oklch(from_var(--fill)_min(l,0.62)_c_h)]"
const choice = "relative cursor-pointer has-checked:ring-2 has-checked:ring-ring has-checked:ring-offset-2 has-checked:ring-offset-background has-focus-visible:outline-2 has-focus-visible:outline-offset-4 has-focus-visible:outline-ring"

function CategoryForm({ category, onDone }: { category?: Category; onDone: () => void }) {
  const [added, setAdded] = useState<string>()
  const [state, action, pending] = useSaved(async (previous, form) => {
    const result: ActionResult = await saveCategory(previous, form)
    setAdded(result.added)
    return result
  }, () => { if (category) onDone() })
  const { list } = useCategories()
  const [name, setName] = useState(category?.name ?? "")
  // A new one starts with a colour nobody has yet, while there is one.
  const [color, setColor] = useState(category?.color ?? COLORS.find((c) => !list.some((other) => other.color === c)) ?? 1)
  const [icon, setIcon] = useState(category?.icon ?? "tag")
  const Icon = (CATEGORY_ICONS.find(([key]) => key === icon) ?? CATEGORY_ICONS[0])[1]
  if (added) return (
    <>
      <p className="text-sm">{name.trim()} is ready. Past transactions stay where they are until you check them: you choose where to look, and nothing moves without your yes.</p>
      <DialogFooter className="sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onDone}>Not now</Button>
        <Button asChild><Link href={checkHref(added)}><ListRestart aria-hidden />Check past transactions</Link></Button>
      </DialogFooter>
    </>
  )
  return (
    // Not `action={action}`: React would empty the form after an error too.
    <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); startTransition(() => action(form)) }} className="grid grid-cols-[minmax(0,1fr)] gap-4">
      {category ? <input type="hidden" name="id" value={category.id} /> : null}
      <div className="flex items-end gap-3">
        <span aria-hidden style={fill(color)} className={cn("grid size-12 shrink-0 place-items-center rounded-[22%] text-white", deep)}><Icon className="size-7" /></span>
        <div className="min-w-0 flex-1"><Field id="category-name" label="Name"><Input id="category-name" name="name" required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} /></Field></div>
      </div>
      <Field id="category-meaning" label="What belongs here" hint="The AI sorts by this. Say what is left out too, if it could be confused with another category.">
        <Textarea id="category-meaning" name="meaning" required maxLength={300} rows={3} defaultValue={category?.meaning} />
      </Field>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Colour</legend>
        <div className="flex flex-wrap gap-2.5">
          {COLORS.map((c) => (
            <label key={c} style={fill(c)} className={cn("size-7 rounded-full bg-(--fill)", choice)}>
              <input type="radio" name="color" value={c} checked={c === color} onChange={() => setColor(c)} aria-label={`Colour ${c}`} className="sr-only" />
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Icon</legend>
        <div className="grid grid-cols-[repeat(auto-fill,minmax(2.25rem,1fr))] gap-1.5">
          {CATEGORY_ICONS.map(([key, Choice]) => (
            <label key={key} className={cn("grid size-9 place-items-center rounded-md text-muted-foreground hover:bg-muted has-checked:text-foreground", choice, "has-checked:ring-offset-0")}>
              <input type="radio" name="icon" value={key} checked={key === icon} onChange={() => setIcon(key)} aria-label={key.replace(/-\d+$/, "").replace(/-/g, " ")} className="sr-only" />
              <Choice className="size-5" aria-hidden />
            </label>
          ))}
        </div>
      </fieldset>
      <Status state={state} />
      <DialogFooter className="sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
      </DialogFooter>
    </form>
  )
}

/** Edits `category`, or adds one. */
export function CategoryDialog({ category, trigger }: { category?: Category; trigger?: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger ?? <Button size="sm"><Plus aria-hidden />Add category</Button>}</DialogTrigger>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg" onOpenAutoFocus={(event) => { event.preventDefault(); (event.currentTarget as HTMLElement).focus({ preventScroll: true }) }}>
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">{category?.name ?? "Add category"}</DialogTitle>
          <DialogDescription className="sr-only">Name, what belongs in it, colour and icon</DialogDescription>
        </DialogHeader>
        <CategoryForm category={category} onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

export function CategoriesList({ categories: all, counts }: { categories: Category[]; counts: Record<string, number> }) {
  const categories = all.filter((c) => !c.removed), removed = all.filter((c) => c.removed)
  const [error, setError] = useState<string>()
  const [moving, startMove] = useTransition()
  const move = (id: string, to: number) => startMove(async () => setError((await moveCategory(id, to)).error))
  const icon = "size-9 text-muted-foreground"
  return (
    <>
      {error ? <p role="alert" className="mb-2 text-sm text-destructive">{error}</p> : null}
      <ul className="divide-y overflow-hidden rounded-lg border">
        {categories.map((category, i) => (
          <li key={category.id} className="flex items-center gap-3 px-3 py-2.5">
            <CategoryTile bucket={category.id} className="size-9" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2 text-sm font-medium"><span className="wrap-anywhere">{category.name}</span>
                <Tip label="Transactions"><span className="font-mono text-xs font-normal text-muted-foreground tabular-nums">{(counts[category.id] ?? 0).toLocaleString("en-CA")}</span></Tip></div>
              <div className="text-xs text-muted-foreground wrap-anywhere">{category.meaning}</div>
            </div>
            <div className="flex shrink-0 items-center max-sm:flex-col">
              <span className="flex">
                <Tip label="Move up"><Button variant="ghost" size="icon" className={icon} disabled={moving || i === 0} onClick={() => move(category.id, i - 1)} aria-label={`Move ${category.name} up`}><ArrowUp aria-hidden /></Button></Tip>
                <Tip label="Move down"><Button variant="ghost" size="icon" className={icon} disabled={moving || i === categories.length - 1} onClick={() => move(category.id, i + 1)} aria-label={`Move ${category.name} down`}><ArrowDown aria-hidden /></Button></Tip>
              </span>
              <span className="flex">
                <Tip label="Check past transactions"><Button asChild variant="ghost" size="icon" className={icon}><Link href={checkHref(category.id)} aria-label={`Check past transactions for ${category.name}`}><ListRestart aria-hidden /></Link></Button></Tip>
                <CategoryDialog key={JSON.stringify(category)} category={category} trigger={<Button variant="ghost" size="icon" className={icon} aria-label={`Edit ${category.name}`}><PencilLine aria-hidden /></Button>} />
                <RemoveCategory category={category} others={categories.filter((c) => c.id !== category.id)} className={icon} />
              </span>
            </div>
          </li>
        ))}
      </ul>
      {removed.length ? (
        <details className="mt-4">
          <summary className="cursor-pointer text-sm text-muted-foreground">Removed ({removed.length})</summary>
          <ul className="mt-2 divide-y rounded-lg border">
            {removed.map((category) => (
              <li key={category.id} className="flex items-center gap-3 px-3 py-2.5">
                <CategoryTile bucket={category.id} className="size-9 opacity-35 grayscale" />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium wrap-anywhere">{category.name}</div>
                  <div className="text-xs text-muted-foreground wrap-anywhere">{category.movedTo ? `Everything went to ${all.find((c) => c.id === category.movedTo)?.name}` : "Its transactions were left unsorted"}</div>
                </div>
                <ConfirmAction action={restoreCategory} fields={{ id: category.id }} title={`Restore ${category.name}?`} confirm="Restore"
                  trigger={<Button variant="outline" size="sm"><Undo2 aria-hidden />Restore</Button>}>
                  Its transactions and rules come back, for everyone in the household. What was sorted again or changed since stays as it is.
                </ConfirmAction>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </>
  )
}
