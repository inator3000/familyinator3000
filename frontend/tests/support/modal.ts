/**
 * A press on the dimmed page around the open popup: naive closes a modal on a
 * mousedown and mouseup outside its card, not on a click alone.
 */
export function pressOutside() {
  const native = [...document.body.querySelectorAll<HTMLDialogElement>('dialog[open]')].at(-1)
  if (native) {
    native.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    native.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    return
  }
  const mask = [...document.body.querySelectorAll<HTMLElement>('.n-modal-mask')].at(-1)
  if (!mask) throw new Error('no popup is open')
  for (const type of ['mousedown', 'mouseup', 'click'])
    mask.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true }))
}
