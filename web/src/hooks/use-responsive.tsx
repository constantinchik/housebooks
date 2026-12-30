import * as React from "react"

const MOBILE_BREAKPOINT = 768 // Example breakpoint
const TABLET_BREAKPOINT = 1024 // Example breakpoint

interface ResponsiveValues {
  isMobile: boolean
  isTablet: boolean
  isLaptop: boolean
}

export function useResponsive(): ResponsiveValues {
  const [isMobile, setIsMobile] = React.useState<boolean>(false)
  const [isTablet, setIsTablet] = React.useState<boolean>(false)
  const [isLaptop, setIsLaptop] = React.useState<boolean>(false)

  React.useEffect(() => {
    const mql = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT - 1}px)`)
    const tql = window.matchMedia(`(max-width: ${TABLET_BREAKPOINT - 1}px)`)

    const onChange = () => {
      setIsMobile(window.innerWidth < MOBILE_BREAKPOINT)
      setIsTablet(
        window.innerWidth >= MOBILE_BREAKPOINT &&
          window.innerWidth < TABLET_BREAKPOINT
      )
      setIsLaptop(window.innerWidth >= TABLET_BREAKPOINT)
    }

    onChange()

    mql.addEventListener("change", onChange)
    tql.addEventListener("change", onChange)

    return () => mql.removeEventListener("change", onChange)
  }, [])

  return { isMobile, isTablet, isLaptop }
}
