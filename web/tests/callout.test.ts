import { describe, expect, it } from "vitest"
import { CALLOUT, drawnOrder, placeCallout } from "@/lib/finance/callout"

describe("stacked bar tooltip", () => {
  it("lists segments as drawn, top to bottom, with credits last and empty ones left out", () => {
    const segments = [["big", 60], ["small", 20], ["none", 0], ["credit", -10]].map(([key, value]) => ({ key, value: Number(value) }))
    expect(drawnOrder(segments).map((s) => s.key)).toEqual(["small", "big", "credit"])
  })

  it("sits beside the bar where there is room, else clear of the chart and inside its width", () => {
    expect(placeCallout({ left: 100, right: 140 }, 1000)).toEqual({ apart: false, left: 140 + CALLOUT.gap, width: CALLOUT.width })
    expect(placeCallout({ left: 900, right: 940 }, 1000)).toEqual({ apart: false, left: 900 - CALLOUT.gap - CALLOUT.width, width: CALLOUT.width })
    expect(placeCallout({ left: 100, right: 140 }, 320)).toEqual({ apart: true, left: 0, width: 320 })
  })
})
