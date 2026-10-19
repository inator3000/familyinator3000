import { INATOR_MOBILE_BREAKPOINT, useMediaQuery } from '@inator/ui-kit'

/** Phone layout: the kit's breakpoint, the same one its scaffold and popups use. */
export function useIsMobile() {
  return useMediaQuery(`(max-width: ${INATOR_MOBILE_BREAKPOINT}px)`)
}
