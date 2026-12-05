/**
 * A press on the dimmed page around the open popup (the open native dialog's backdrop).
 */
export function pressOutside() {
  const native = [...document.body.querySelectorAll<HTMLDialogElement>('dialog[open]')].at(-1)
  if (!native) throw new Error('no popup is open')
  native.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
  native.dispatchEvent(new MouseEvent('click', { bubbles: true }))
}
