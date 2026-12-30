"use client"

import { useEffect, useRef, useState } from "react"
import { ImagePlus, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { GroupPhoto } from "./entity"

/** Twice the largest size it is shown at (96×64 here; rows are 88×60), so it stays sharp and loads fast. */
const WIDTH = 192
const HEIGHT = 128

/** The middle of the photo at the size the app shows. */
async function shrink(file: File): Promise<File> {
  const bitmap = await createImageBitmap(file)
  const scale = Math.max(WIDTH / bitmap.width, HEIGHT / bitmap.height)
  const canvas = document.createElement("canvas")
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const context = canvas.getContext("2d")!
  context.imageSmoothingQuality = "high"
  // A see-through picture would turn black as a JPEG.
  context.fillStyle = "#fff"
  context.fillRect(0, 0, WIDTH, HEIGHT)
  const [width, height] = [bitmap.width * scale, bitmap.height * scale]
  context.drawImage(bitmap, (WIDTH - width) / 2, (HEIGHT - height) / 2, width, height)
  bitmap.close()
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85))
  if (!blob) throw new Error("No image")
  return new File([blob], "photo.jpg", { type: "image/jpeg" })
}

/** The group's picture in its form, saved with the rest: `photo` carries a new one, `remove_photo` drops it. */
export function GroupPhotoField({ group }: { group?: { id?: string; photo?: string | null; emoji?: string | null } }) {
  const picker = useRef<HTMLInputElement>(null)
  const sent = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<string>()
  const [removed, setRemoved] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  const choose = async (file?: File) => {
    if (!file || !sent.current) return
    try {
      const small = await shrink(file)
      const files = new DataTransfer()
      files.items.add(small)
      sent.current.files = files.files
      setPreview(URL.createObjectURL(small))
      setRemoved(false)
      setError("")
    } catch {
      setError("This photo can’t be read. Try a JPEG or PNG.")
    }
  }
  const remove = () => {
    if (sent.current) sent.current.value = ""
    if (picker.current) picker.current.value = ""
    setPreview(undefined)
    setRemoved(true)
  }
  const saved = !removed && group?.id && group.photo ? group.photo : null
  const box = "h-16 w-24 rounded-lg"
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm leading-none font-medium">Photo</span>
      <div className="flex items-center gap-3">
        {preview
          // eslint-disable-next-line @next/next/no-img-element -- a local preview
          ? <img src={preview} alt="" className={`${box} shrink-0 object-cover`} />
          : <GroupPhoto group={{ id: group?.id ?? "", photo: saved, emoji: group?.emoji ?? null, color: null }} className={box} />}
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => picker.current?.click()}><ImagePlus aria-hidden />{preview || saved ? "Change" : "Choose photo"}</Button>
          {preview || saved ? <Button type="button" variant="ghost" size="sm" onClick={remove}><Trash2 aria-hidden />Remove</Button> : null}
        </div>
      </div>
      <input ref={picker} type="file" accept="image/*" hidden aria-label="Group photo" onChange={(event) => void choose(event.target.files?.[0])} />
      <input ref={sent} type="file" name="photo" hidden tabIndex={-1} aria-hidden />
      {removed ? <input type="hidden" name="remove_photo" value="1" /> : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    </div>
  )
}
