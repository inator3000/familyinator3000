// naive's focus trap looks for a control as the popup starts to open. A popup whose
// content comes later (a family still loading) or one opened over another popup (a
// delete confirmation) can be left with focus on the trap's own sentinel, outside
// the card, so Tab and a screen reader start from nowhere. ui-kit's ResponsiveDrawer
// moves focus in after it opens; ModalCard (ui-kit 1.2.0) does not.
// TEMPORARY, until ModalCard moves focus in itself (ui-kit #115, the same kit change as the
// FormField group spacing in styles/family.css); then delete this file and its callers.

const FOCUSABLE =
  'button:not(:disabled), input:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'

/** Focuses the first control of the popup holding ``inside``, unless focus is already in it. */
export function focusPopup(inside: Element | null | undefined) {
  const card = inside?.closest<HTMLElement>('.inator-modal-card')
  if (!card || card.contains(document.activeElement)) return
  const body = card.querySelector<HTMLElement>('.n-card-content')
  const target =
    body?.querySelector<HTMLElement>(FOCUSABLE) ?? card.querySelector<HTMLElement>(FOCUSABLE)
  target?.focus({ preventScroll: true })
}
