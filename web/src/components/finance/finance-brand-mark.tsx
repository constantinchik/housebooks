"use client"

import { useId, useState } from "react"

/**
 * Finance mark: a thick coin ring drawn as a bright "C"
 * with a dark wedge on the right (separated by thin gaps), and a bold dollar sign in the
 * theme's server colour. On sidebar toggle the dollar sign pulses.
 */

export const BRAND_LIGHT = "#03cafa"
export const BRAND_DARK = "#0b6680"

/** Coin ring: outer r=380, 110 thick, as one even-odd path. */
const RING =
  "M132 512 A380 380 0 1 0 892 512 A380 380 0 1 0 132 512 Z " +
  "M242 512 A270 270 0 1 1 782 512 A270 270 0 1 1 242 512 Z"

const DOLLAR_S = "M600 405 Q560 365 510 365 Q425 365 425 435 Q425 495 512 512 Q600 530 600 590 Q600 660 512 660 Q455 660 420 620"

export function FinanceBrandMark({ expanded }: { expanded: boolean }) {
  const id = useId()
  const [previousExpanded, setPreviousExpanded] = useState(expanded)
  const [motion, setMotion] = useState<"expand" | "collapse">()

  // Same toggle-pulse bookkeeping as the SidebarBrandMark: replay on every toggle.
  if (previousExpanded !== expanded) {
    setPreviousExpanded(expanded)
    setMotion(expanded ? "expand" : "collapse")
  }

  return (
    <svg
      viewBox="100 100 824 824"
      width="32"
      height="32"
      className="sidebar-brand-mark finance-brand-mark"
      data-expanded={expanded}
      data-motion={motion}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <clipPath id={`${id}-wedge`}>
          <polygon points="512,512 1063.6,81 1300,512 1063.6,943" />
        </clipPath>
        <mask id={`${id}-gap`} maskUnits="userSpaceOnUse" x="-20" y="-20" width="1064" height="1064">
          <rect x="-20" y="-20" width="1064" height="1064" fill="#fff" />
          <path d="M512 512 L866.6 235 M512 512 L866.6 789" stroke="#000" strokeWidth="44" />
        </mask>
      </defs>
      <g mask={`url(#${id}-gap)`}>
        <path fill={BRAND_LIGHT} fillRule="evenodd" d={RING} />
        <path fill={BRAND_DARK} fillRule="evenodd" clipPath={`url(#${id}-wedge)`} d={RING} />
      </g>
      <g className="finance-mark-glyph" fill="none" stroke="var(--server-fill)" strokeLinecap="round">
        <path d={DOLLAR_S} strokeWidth="64" />
        <path d="M512 300 V725" strokeWidth="56" />
      </g>
    </svg>
  )
}
