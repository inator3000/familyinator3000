import { INATOR_MOBILE_BREAKPOINT, useMediaQuery } from '@inator/ui-kit'

/** Phone layout: the kit's breakpoint, the same one its scaffold and popups use. */
export function useIsMobile() {
  return useMediaQuery(`(max-width: ${INATOR_MOBILE_BREAKPOINT}px)`)
}

/** Phones up to 600 px: the family diagram (person page, Dashboard) shows parents, grandparents
 * and children in readable cards instead of the whole scaled family (Misaka 19176). */
export function usePhoneFamily() {
  return useMediaQuery('(max-width: 600px)')
}

/** Phones under 375 px: the tree toolbar's corner keeps View and Legend, Export moves into the View sheet. */
export function useNarrowPhone() {
  return useMediaQuery('(max-width: 374px)')
}

/** The page grids (`.fam-grid--main` / `--wide` in family.css) are one column below 900 px. */
export function useOneColumn() {
  return useMediaQuery('(max-width: 899px)')
}
