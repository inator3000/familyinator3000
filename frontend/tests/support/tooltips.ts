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

const shownTooltips = () =>
  [...document.body.querySelectorAll('.n-tooltip')].map((tip) => tip.textContent?.trim())

/** Naive UI opens a tooltip after its delay, 350 ms at the longest here. */
export async function expectNoTooltip(element: Element) {
  pointAt(element)
  await new Promise((resolve) => setTimeout(resolve, 450))
  await flushPromises()
  expect(shownTooltips()).toEqual([])
}

export async function expectTooltip(element: Element, label: string) {
  pointAt(element)
  await vi.waitFor(() => expect(shownTooltips()).toContain(label), { timeout: 3000 })
}
