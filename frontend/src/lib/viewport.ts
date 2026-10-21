import { INATOR_MOBILE_BREAKPOINT, useMediaQuery } from '@inator/ui-kit'

/** Phone layout: the kit's breakpoint, the same one its scaffold and popups use. */
export function useIsMobile() {
  return useMediaQuery(`(max-width: ${INATOR_MOBILE_BREAKPOINT}px)`)
}

/** The page grids (`.fam-grid--main` / `--wide` in family.css) are one column below 900 px. */
export function useOneColumn() {
  return useMediaQuery('(max-width: 899px)')
}
