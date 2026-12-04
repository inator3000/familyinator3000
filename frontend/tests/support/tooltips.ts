import { flushPromises } from '@vue/test-utils'
import { expect, vi } from 'vitest'

/** The device the page runs on: a touch screen answers (hover: none), whatever its width. */
export function device({ hover, narrow = false }: { hover: boolean; narrow?: boolean }) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: /hover: hover/.test(query) ? hover : /max-width/.test(query) ? narrow : false,
    media: query,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  }))
}

/** What a mouse moving onto a button sends, and what a finger's tap makes the browser send too. */
function pointAt(element: Element) {
  element.dispatchEvent(new MouseEvent('mouseenter'))
}

/** A tooltip drawn in the page (the browser's own `title` is not one: no touch screen shows it). */
const shownTooltips = () =>
  [...document.body.querySelectorAll('[role="tooltip"], .n-tooltip')].map((tip) =>
    tip.textContent?.trim(),
  )

/** After a tap nothing stands over the page: a delayed tooltip would have opened by 450 ms. */
export async function expectNoTooltip(element: Element) {
  pointAt(element)
  await new Promise((resolve) => setTimeout(resolve, 450))
  await flushPromises()
  expect(shownTooltips()).toEqual([])
}

/** A mouse is told the button's name: the browser's tooltip, its `title`. */
export async function expectTooltip(element: Element, label: string) {
  await flushPromises()
  expect(element.getAttribute('title')).toBe(label)
}
