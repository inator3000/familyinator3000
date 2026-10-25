import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import wide from '../fixtures/lysenko-taras-all-3-2.json'
import small from '../fixtures/stress-single-parent.json'

// Misaka 19673: «мб просто зробити зону зі скролом для mini tree (без полосок, як у /tree)».
// happy-dom has no layout: the card is CARD px wide, and a name is drawn in NAME px (the phone's
// mini cards; the computer's are 12.5 px). The page measures both; here they are given.
let CARD = 300
let NAME = 10.5
let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  CARD = 300
  NAME = 10.5
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.classList.contains('fam-tree') ? CARD : 0
  })
  const measured = globalThis.getComputedStyle
  vi.stubGlobal('getComputedStyle', (element: Element, pseudo?: string | null) =>
    element.classList.contains('fam-node__given')
      ? ({ fontSize: `${NAME}px` } as CSSStyleDeclaration)
      : measured(element, pseudo),
  )
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

async function draw(tree: unknown, selected: string, compact = true) {
  wrapper = mount(TreeCanvas, {
    props: { tree: tree as Tree, mode: 'mini', compact, selected },
    attachTo: document.body,
  })
  await flushPromises()
}
const host = () => wrapper!.element as HTMLElement
/** The diagram's placement in the card: its offset and its scale. */
function placement() {
  const layer = host().querySelector<HTMLElement>('.fam-tree__layer')!
  const [, x, k] = /translate\(([-\d.e]+)px, [-\d.e]+px\) scale\(([\d.e]+)\)/.exec(
    layer.style.transform,
  )!
  return { x: Number(x), k: Number(k) }
}
const cards = () => [...host().querySelectorAll<HTMLElement>('button.fam-node[data-person]')]
const cardOf = (id: string) => cards().find((card) => card.dataset.person === id)!
/** Where a card's left edge, middle and right edge are in the card on screen. */
function onScreen(card: HTMLElement) {
  const { x, k } = placement()
  const left = x + Number.parseFloat(card.style.left) * k - host().scrollLeft
  const width = Number.parseFloat(card.style.width) * k
  return { left, middle: left + width / 2, right: left + width }
}
async function scrollTo(left: number) {
  host().scrollLeft = left
  host().dispatchEvent(new Event('scroll'))
  await flushPromises()
}
const fades = () =>
  ['start', 'end'].filter((edge) => host().classList.contains(`fam-tree--fade-${edge}`))
const pointer = (type: string, clientX: number, buttons = type === 'pointerup' ? 0 : 1) =>
  new PointerEvent(type, {
    bubbles: true,
    pointerId: 1,
    pointerType: 'mouse',
    button: 0,
    buttons,
    clientX,
  })

describe('the mini tree wider than its card (a phone, 390 px)', () => {
  const taras = wide.focus_id

  it('keeps the names at 11 px or more and swipes sideways, opening on the page’s person', async () => {
    await draw(wide, taras)
    const { k } = placement()
    expect(k * NAME).toBeGreaterThanOrEqual(11 - 1e-6)
    // The diagram is wider than the card: the card scrolls over all of it.
    const extent = host().querySelector<HTMLElement>('.fam-tree__extent')!
    expect(Number.parseFloat(extent.style.width)).toBeGreaterThan(CARD * 2)
    expect(host().scrollLeft).toBeGreaterThan(0)
    expect(onScreen(cardOf(taras)).middle).toBeCloseTo(CARD / 2, 0)
  })

  it('fades only the edges with more of the tree behind them', async () => {
    await draw(wide, taras)
    expect(fades()).toEqual(['start', 'end'])
    await scrollTo(0)
    expect(fades()).toEqual(['end'])
    const extent = Number.parseFloat(
      host().querySelector<HTMLElement>('.fam-tree__extent')!.style.width,
    )
    await scrollTo(extent - CARD)
    expect(fades()).toEqual(['start'])
  })

  it('pans on a mouse drag without opening the card under it; a click opens it', async () => {
    await draw(wide, taras)
    const start = host().scrollLeft
    const card = cardOf(taras)
    card.dispatchEvent(pointer('pointerdown', 200))
    card.dispatchEvent(pointer('pointermove', 140))
    card.dispatchEvent(pointer('pointerup', 140))
    card.click()
    expect(host().scrollLeft).toBe(start + 60)
    expect(wrapper!.emitted('select')).toBeUndefined()
    // A press that hardly moves is a click.
    card.dispatchEvent(pointer('pointerdown', 140))
    card.dispatchEvent(pointer('pointermove', 142))
    card.dispatchEvent(pointer('pointerup', 142))
    card.click()
    expect(wrapper!.emitted('select')).toEqual([[taras]])
    expect(host().scrollLeft).toBe(start + 60)
  })

  it('stops panning when the button is no longer held, though the release went elsewhere', async () => {
    await draw(wide, taras)
    const start = host().scrollLeft
    const card = cardOf(taras)
    card.dispatchEvent(pointer('pointerdown', 200))
    // Released outside the card (or into a Mac Ctrl+click's menu): no pointerup here.
    card.dispatchEvent(pointer('pointermove', 140, 0))
    card.dispatchEvent(pointer('pointermove', 100, 0))
    await flushPromises()
    expect(host().scrollLeft).toBe(start)
    expect(host().classList).not.toContain('fam-tree--dragging')
  })

  it('brings a card the keyboard reaches out from under the edge', async () => {
    await draw(wide, taras)
    await scrollTo(0)
    // A card off the card's right edge, with more of the tree after it.
    const extent = Number.parseFloat(
      host().querySelector<HTMLElement>('.fam-tree__extent')!.style.width,
    )
    const next = cards().find(
      (card) => onScreen(card).left > CARD && onScreen(card).right < extent - CARD,
    )!
    next.focus()
    next.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
    await flushPromises()
    // In view, clear of the fade that still covers the right edge.
    expect(fades()).toContain('end')
    expect(onScreen(next).right).toBeLessThanOrEqual(CARD - 24)
    expect(onScreen(next).left).toBeGreaterThanOrEqual(24)
  })
})

describe('the mini tree that fits its card', () => {
  it('is drawn whole and centred, with nothing to scroll (a phone)', async () => {
    await draw(small, small.focus_id)
    expect(placement().k * NAME).toBeGreaterThanOrEqual(11 - 1e-6)
    expect(host().querySelector('.fam-tree__extent')).toBeNull()
    expect(host().scrollLeft).toBe(0)
    expect(fades()).toEqual([])
    const left = Math.min(...cards().map((card) => onScreen(card).left))
    const right = Math.max(...cards().map((card) => onScreen(card).right))
    expect(left).toBeGreaterThan(0)
    expect(right).toBeLessThan(CARD)
    expect((left + right) / 2).toBeCloseTo(CARD / 2, -1)
  })

  it('looks as before on a computer: at full size, centred', async () => {
    CARD = 958
    NAME = 12.5
    await draw(small, small.focus_id, false)
    expect(placement().k).toBe(1)
    expect(host().querySelector('.fam-tree__extent')).toBeNull()
    expect(fades()).toEqual([])
  })
})
