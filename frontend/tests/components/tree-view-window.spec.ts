import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The tree's View settings in a window over the tree (Misaka 18748): on a desktop the
// kit's FloatingPanel, centred on the tree page and never taller than it; on a phone the
// kit's bottom sheet with Done. The real API client runs; only the network is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

const SETTINGS = {
  mode: 'direct',
  newer_on_top: false,
  family_sides: false,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: false,
  generation_labels: false,
}

const patches: Record<string, unknown>[] = []

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const request = input instanceof Request ? input : null
  const url = new URL(String(request ? request.url : input), 'https://family.example.test')
  const method = (request?.method ?? init?.method ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') {
      const body = JSON.parse(request ? await request.clone().text() : String(init?.body))
      patches.push(body)
      Object.assign(SETTINGS, body)
    }
    return Response.json(SETTINGS)
  }
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykola, mode: SETTINGS.mode, total: mykola.people.length })
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } }).happyDOM

/** The tree page's box: the area under a 56 px app bar on a 1280 × 720 screen. */
const PAGE = { left: 0, top: 56, width: 1280, height: 664 }

const viewButton = () =>
  [...document.body.querySelectorAll<HTMLButtonElement>('button[aria-haspopup="dialog"]')].find(
    (item) =>
      item.textContent?.trim() === 'View' || item.getAttribute('aria-label') === 'Tree view',
  )!
/** An element's accessible name: its aria-label, the text it is labelled by, or its text. */
const nameOf = (item: Element) => {
  const label = item.getAttribute('aria-label')
  if (label) return label
  const by = item.getAttribute('aria-labelledby')
  if (by)
    return by
      .split(' ')
      .map((id) => document.getElementById(id)?.textContent?.trim() ?? '')
      .join(' ')
  return item.textContent?.trim() ?? ''
}
const window_ = () =>
  [...document.body.querySelectorAll<HTMLElement>('[role="dialog"], dialog[open]')].find(
    (item) => nameOf(item) === 'Tree view',
  )
const control = (name: string) =>
  [
    ...document.body.querySelectorAll<HTMLElement>(
      'button, input, [role="switch"], [role="radiogroup"], [role="combobox"], [aria-label]',
    ),
  ].find((item) => nameOf(item) === name)
const settle = async () => {
  await flushPromises()
  await new Promise((done) => setTimeout(done, 20))
  await flushPromises()
}

/** Every control of the View, as Misaka knows them. */
const CONTROLS = [
  'Which relatives',
  'Generations of ancestors',
  'Generations of descendants',
  'Newer generations on top',
  'Patronymic',
  'Age',
  'City',
  'Relation',
  'Distance',
  'Photo size',
  'Card style',
  'Colour by family side',
  'Minimap',
  'Generation labels',
]

describe('the tree view window', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    patches.length = 0
    Object.assign(SETTINGS, { ancestors: null })
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    happy.setViewport({ width: 1280, height: 720 })
    const original = HTMLElement.prototype.getBoundingClientRect
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: HTMLElement,
    ) {
      if (!this.classList.contains('tree-page')) return original.call(this)
      return DOMRect.fromRect({ x: PAGE.left, y: PAGE.top, width: PAGE.width, height: PAGE.height })
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    happy.setViewport({ width: 1024, height: 768 })
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/tree', component: TreeView }],
    })
    await router.push(`/tree?focus=${mykola.focus_id}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router], stubs: { transition: false } }, attachTo: document.body },
    )
    await settle()
    viewButton().focus()
    viewButton().click()
    await settle()
  }

  it('at 1280 × 720 View opens a window that fits the tree page and holds every control', async () => {
    await open()
    const panel = window_()
    expect(panel, 'a dialog named "Tree view"').toBeTruthy()
    // Not modal: the tree behind it stays live.
    expect(panel!.getAttribute('aria-modal')).not.toBe('true')
    expect(viewButton().getAttribute('aria-expanded')).toBe('true')
    expect(panel!.textContent).toContain(
      'Changes apply at once and stay as your view of this archive.',
    )
    // Never taller than the tree page less 12 px a side, so its body scrolls inside it.
    expect(panel!.style.maxHeight).toBe(`${PAGE.height - 24}px`)
    expect(panel!.style.width).toBe('680px')
    // Changes apply at once: no Done on a desktop (the phone sheet has one).
    expect(
      [...panel!.querySelectorAll('button')].some((item) => item.textContent?.trim() === 'Done'),
    ).toBe(false)
    for (const name of CONTROLS) {
      const item = control(name)
      expect(item, name).toBeTruthy()
      expect(panel!.contains(item!), `${name} is in the window`).toBe(true)
    }
    // The groups, in their order.
    const groups = [...panel!.querySelectorAll('legend')].map((item) => item.textContent?.trim())
    expect(groups.filter((name) => ['Relatives', 'Cards', 'Canvas'].includes(name!))).toEqual([
      'Relatives',
      'Cards',
      'Canvas',
    ])
  })

  it('closes on Escape, on × and on a click on the tree, and gives focus back to View', async () => {
    await open()
    document.activeElement!.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }),
    )
    await settle()
    expect(window_()).toBeUndefined()
    expect(document.activeElement).toBe(viewButton())

    viewButton().click()
    await settle()
    control('Close Tree view')!.click()
    await settle()
    expect(window_()).toBeUndefined()
    expect(document.activeElement).toBe(viewButton())

    viewButton().click()
    await settle()
    expect(window_()).toBeTruthy()
    const tree =
      document.body.querySelector('.tree-page svg') ?? document.body.querySelector('.tree-page')!
    tree.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    await settle()
    expect(window_()).toBeUndefined()
    expect(document.activeElement).toBe(viewButton())
  })

  // Safari and Firefox on macOS do not focus a clicked button: the window
  // cannot learn View from the focus, and a press on it counted as a press
  // outside, closed the window, and the click opened it again at once.
  it('a click on View that does not focus it opens and closes the window', async () => {
    await open()
    control('Close Tree view')!.click()
    await settle()
    expect(window_()).toBeUndefined()
    // From here no click moves the focus to View.
    async function pressAndClick() {
      viewButton().dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
      viewButton().dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0 }))
      viewButton().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
      await settle()
    }
    ;(document.activeElement as HTMLElement | null)?.blur()
    await pressAndClick()
    expect(window_()).toBeTruthy()
    ;(document.activeElement as HTMLElement | null)?.blur()
    await pressAndClick()
    expect(window_()).toBeUndefined()
    expect(viewButton().getAttribute('aria-expanded')).toBe('false')
  })

  it('stays open while a select inside it is used, and saves the choice', async () => {
    await open()
    const select = control('Generations of ancestors') as HTMLSelectElement
    select.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    await settle()
    expect(window_(), 'a press on the native select keeps the window open').toBeTruthy()
    select.value = [...select.options].find((option) => option.textContent === '4')!.value
    select.dispatchEvent(new Event('change', { bubbles: true }))
    await settle()
    expect(window_(), 'the window is still open').toBeTruthy()
    expect(patches).toContainEqual(expect.objectContaining({ ancestors: 4 }))
  })

  it('on a phone View opens the bottom sheet with every control and Done', async () => {
    happy.setViewport({ width: 390, height: 844 })
    await open()
    const sheet = window_()
    expect(sheet, 'a sheet named "Tree view"').toBeTruthy()
    for (const name of CONTROLS) expect(sheet!.contains(control(name)!), name).toBe(true)
    const done = [...sheet!.querySelectorAll('button')].find(
      (item) => item.textContent?.trim() === 'Done',
    )
    expect(done).toBeTruthy()
    done!.click()
    await settle()
    await new Promise((done) => setTimeout(done, 400))
    expect(window_()).toBeUndefined()
  })
})
