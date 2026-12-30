"use client"

import { useEffect, useRef, useState } from "react"
import { ImagePlus, PencilLine, Plus, Trash2, Undo2 } from "lucide-react"
import { BrandMark, BrandTile } from "@/components/finance/brand-mark"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { ShowMore } from "@/components/finance/show-more"
import { Tip } from "@/components/finance/tip"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { resetBrand, saveBrand } from "@/app/admin/brands/actions"
import type { TypeChoice } from "@/lib/finance/categories"
import type { BrandUse, Unbranded } from "@/lib/finance/brand-settings"
import { brandWords, type Brand } from "@/lib/finance/brands"
import { cn } from "@/lib/utils"
import { Field, Status, useSaved } from "./form-bits"

/** Three times the usual size on screen. */
const SIZE = 96

/** The whole picture on a square tile, and the colour it has most of. */
async function prepare(file: File): Promise<{ file: File; color: string | null }> {
  const bitmap = await createImageBitmap(file)
  const canvas = document.createElement("canvas")
  canvas.width = canvas.height = SIZE
  const context = canvas.getContext("2d")!
  context.imageSmoothingQuality = "high"
  // See-through logos are drawn for white far more often than for black.
  context.fillStyle = "#fff"
  context.fillRect(0, 0, SIZE, SIZE)
  const scale = Math.min(SIZE / bitmap.width, SIZE / bitmap.height)
  const [width, height] = [bitmap.width * scale, bitmap.height * scale]
  context.drawImage(bitmap, (SIZE - width) / 2, (SIZE - height) / 2, width, height)
  bitmap.close()
  const { data } = context.getImageData(0, 0, SIZE, SIZE)
  const tally = new Map<number, [count: number, r: number, g: number, b: number]>()
  for (let i = 0; i < data.length; i += 4) {
    const [r, g, b] = [data[i], data[i + 1], data[i + 2]]
    if (Math.max(r, g, b) - Math.min(r, g, b) < 50) continue // white, grey, black
    const key = (r >> 5 << 6) | (g >> 5 << 3) | (b >> 5)
    const sum = tally.get(key) ?? [0, 0, 0, 0]
    tally.set(key, [sum[0] + 1, sum[1] + r, sum[2] + g, sum[3] + b])
  }
  const [most] = [...tally.values()].sort((a, b) => b[0] - a[0])
  const color = most && most[0] > data.length / 4 / 50 ? `#${most.slice(1).map((sum) => Math.round(sum / most[0]).toString(16).padStart(2, "0")).join("")}` : null
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"))
  if (!blob) throw new Error("No image")
  return { file: new File([blob], "logo.png", { type: "image/png" }), color }
}

function BrandForm({ brand, startName, type, onDone }: { brand?: Brand; startName?: string; type?: TypeChoice; onDone: () => void }) {
  const [state, action, pending] = useSaved(saveBrand, onDone)
  const picker = useRef<HTMLInputElement>(null)
  const sent = useRef<HTMLInputElement>(null)
  const [name, setName] = useState(brand?.name ?? startName ?? "")
  const [color, setColor] = useState(brand?.color ?? "#64748b")
  const [shown, setShown] = useState(!brand?.hidden)
  const [preview, setPreview] = useState<string>()
  const [removed, setRemoved] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])
  const uploaded = brand?.src?.startsWith("/api/")
  const kept = removed ? (brand?.builtIn ? `/brands/${brand.id}.webp` : null) : brand?.src ?? null

  const choose = async (file?: File) => {
    if (!file || !sent.current) return
    try {
      const logo = await prepare(file)
      const files = new DataTransfer()
      files.items.add(logo.file)
      sent.current.files = files.files
      setPreview(URL.createObjectURL(logo.file))
      setRemoved(false)
      if (logo.color) setColor(logo.color)
      setError("")
    } catch {
      setError("This picture can’t be read. Try a PNG or JPEG.")
    }
  }
  const remove = () => {
    if (sent.current) sent.current.value = ""
    if (picker.current) picker.current.value = ""
    setPreview(undefined)
    setRemoved(true)
  }
  return (
    <form action={action} className="grid grid-cols-[minmax(0,1fr)] gap-4">
      {brand ? <input type="hidden" name="id" value={brand.id} /> : null}
      <div className="flex items-center gap-3">
        <BrandTile brand={{ color, src: preview ?? kept }} type={type} className="size-16" />
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => picker.current?.click()}><ImagePlus aria-hidden />{preview || kept ? "Change logo" : "Choose logo"}</Button>
          {preview || (uploaded && !removed) ? <Button type="button" variant="ghost" size="sm" onClick={remove}>{brand?.builtIn ? <><Undo2 aria-hidden />Built-in logo</> : <><Trash2 aria-hidden />Remove</>}</Button> : null}
        </div>
        <input ref={picker} type="file" accept="image/*" hidden aria-label="Logo" onChange={(event) => void choose(event.target.files?.[0])} />
        <input ref={sent} type="file" name="logo" hidden tabIndex={-1} aria-hidden />
        {removed ? <input type="hidden" name="remove_logo" value="1" /> : null}
      </div>
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-4">
        <Field id="brand-name" label="Name"><Input id="brand-name" name="name" required maxLength={60} value={name} onChange={(event) => setName(event.target.value)} /></Field>
        <Field id="brand-color" label="Colour"><input id="brand-color" name="color" type="color" value={color} onChange={(event) => setColor(event.target.value)} className="h-9 w-14 cursor-pointer rounded-md border border-input bg-transparent p-1" /></Field>
      </div>
      <Field id="brand-match" label="Shop names that start with" hint="One per line. In quotes, only the whole name matches. With a * in front, the word can be anywhere.">
        <Textarea id="brand-match" name="match" required rows={4} defaultValue={(brand?.match ?? (startName ? [startName] : [])).join("\n")} className="font-mono text-sm" />
      </Field>
      <div className="flex items-center gap-3">
        <Switch id="brand-shown" checked={shown} onCheckedChange={setShown} />
        <input type="hidden" name="shown" value={shown ? "1" : "0"} />
        <Label htmlFor="brand-shown">Show the logo and colour</Label>
      </div>
      <Status state={state} />
      <DialogFooter className="sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
      </DialogFooter>
    </form>
  )
}

/** Edits `brand`, or adds one, starting from a shop's name. */
export function BrandDialog({ brand, startName, type, trigger }: { brand?: Brand; startName?: string; /** What the shop sells, for its tile until it has a logo. */ type?: TypeChoice; trigger?: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger ?? <Button size="sm"><Plus aria-hidden />Add brand</Button>}</DialogTrigger>
      <DialogContent className="sm:max-w-md" onOpenAutoFocus={(event) => { event.preventDefault(); (event.currentTarget as HTMLElement).focus({ preventScroll: true }) }}>
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">{brand ? brand.name : "Add brand"}</DialogTitle>
          <DialogDescription className="sr-only">Logo, colour and the shop names it belongs to</DialogDescription>
        </DialogHeader>
        <BrandForm brand={brand} startName={startName} type={type} onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

const row = "flex items-center gap-3 px-3 py-2.5"
const icon = "size-9 text-muted-foreground"

function BrandRow({ use: { brand, count, names, type } }: { use: BrandUse }) {
  // Its own name is said already.
  const others = names.filter((name) => brandWords(name) !== brandWords(brand.name))
  return (
    <li className={row}>
      <BrandTile brand={brand} type={type} className={cn("size-9", brand.hidden && "opacity-35 grayscale")} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium"><span className="wrap-anywhere">{brand.name}</span>
          {brand.hidden ? <Badge variant="outline">Hidden</Badge> : null}{brand.edited ? <Badge variant="secondary">{brand.builtIn ? "Changed" : "Added"}</Badge> : null}</div>
        {others.length || !names.length ? <div className="text-xs text-muted-foreground wrap-anywhere">{names.length ? <>{others.slice(0, 3).join(" · ")}{others.length > 3 ? ` +${others.length - 3}` : ""}</> : "Not in your data"}</div> : null}
      </div>
      {count ? <span className="shrink-0 font-mono text-sm text-muted-foreground tabular-nums"><span className="sr-only">Transactions: </span>{count.toLocaleString("en-CA")}</span> : null}
      <div className="flex shrink-0 items-center">
        {brand.edited ? (
          <ConfirmAction action={resetBrand} fields={{ id: brand.id }} title={brand.builtIn ? `Undo the changes to ${brand.name}?` : `Remove ${brand.name}?`} confirm={brand.builtIn ? "Undo changes" : "Remove"} danger={!brand.builtIn}
            trigger={<Tip label={brand.builtIn ? "Undo changes" : "Remove"}><Button variant="ghost" size="icon" className={icon} aria-label={brand.builtIn ? `Undo the changes to ${brand.name}` : `Remove ${brand.name}`}>{brand.builtIn ? <Undo2 aria-hidden /> : <Trash2 aria-hidden />}</Button></Tip>}>
            {brand.builtIn ? "Its built-in logo, colour and names come back." : "Its shops show their category’s icon again. You’d need the logo file to put it back."}
          </ConfirmAction>
        ) : null}
        <BrandDialog key={JSON.stringify(brand)} brand={brand} type={type} trigger={<Button variant="ghost" size="icon" className={icon} aria-label={`Edit ${brand.name}`}><PencilLine aria-hidden /></Button>} />
      </div>
    </li>
  )
}

export function BrandsList({ used, without, unused }: { used: BrandUse[]; without: Unbranded[]; unused: number }) {
  const [query, setQuery] = useState("")
  const needle = query.trim().toLowerCase()
  const has = (...texts: string[]) => !needle || texts.some((text) => text.toLowerCase().includes(needle))
  const brands = used.filter((u) => has(u.brand.name, ...u.names)), shops = without.filter((shop) => has(shop.name))
  const list = "divide-y overflow-hidden rounded-lg border"
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <Input type="search" aria-label="Search brands and shops" placeholder="Search" value={query} onChange={(event) => setQuery(event.target.value)} className="sm:max-w-md" />
      <section>
        <h3 className="mb-2 text-sm font-semibold">In your data <span className="font-mono font-normal text-muted-foreground">{brands.length}</span></h3>
        {brands.length ? <ShowMore key={needle} as="ul" visible={needle ? 1000 : 20} className={list}>{brands.map((u) => <BrandRow key={u.brand.id} use={u} />)}</ShowMore>
          : <p className="rounded-lg border border-dashed px-3 py-6 text-center text-sm text-muted-foreground">{needle ? `No brand matches “${query.trim()}”.` : "No known brands yet."}</p>}
        {needle ? null : <p className="mt-2 text-xs text-muted-foreground">{unused} more are built in and show up here with their first transaction.</p>}
      </section>
      {shops.length ? (
        <section>
          <h3 className="mb-2 text-sm font-semibold">Without a logo <span className="font-mono font-normal text-muted-foreground">{shops.length.toLocaleString("en-CA")}</span></h3>
          <ShowMore key={needle} as="ul" visible={10} className={list}>
            {shops.map((shop) => (
              <li key={shop.name} className={row}>
                <BrandMark name={shop.name} type={shop.type} className="size-9" />
                <span className="min-w-0 flex-1 text-sm font-medium wrap-anywhere">{shop.name}</span>
                <span className="shrink-0 font-mono text-sm text-muted-foreground tabular-nums"><span className="sr-only">Transactions: </span>{shop.count.toLocaleString("en-CA")}</span>
                <BrandDialog startName={shop.name} type={shop.type} trigger={<Button variant="ghost" size="icon" className={icon} aria-label={`Add a logo for ${shop.name}`}><ImagePlus aria-hidden /></Button>} />
              </li>
            ))}
          </ShowMore>
        </section>
      ) : null}
    </div>
  )
}
