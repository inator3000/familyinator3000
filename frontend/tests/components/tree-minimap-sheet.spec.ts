import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import { setTokensFromResponse } from '../../src/api/client'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// A phone (390 × 844): the person sheet peeks at the bottom, and the minimap wakes while the
// tree is panned. Nothing is laid out here, so the canvas and the sheet report the boxes a
// browser gives them: the canvas under the 57 px header, the sheet 10 px above the bottom,
// 203 px tall with its padding (12 + 6) and border (1 + 1), which its content box leaves out.
const CANVAS = { left: 0, top: 57, right: 390, bottom: 844 }
const PEEK = { left: 10, top: 631, right: 380, bottom: 834 }
let SHEET = PEEK
const SHEET_CONTENT = { width: 346, height: 183 }

const SETTINGS = {
  mode: 'direct',
  newer_on_top: false,
  family_sides: false,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: true,
  generation_labels: false,
}

async function reply(input: unknown): Promise<Response> {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/me/tree-settings') return Response.json(SETTINGS)
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykola, mode: 'direct', total: mykola.people.length })
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const rect = (box: { left: number; top: number; right: number; bottom: number }) =>
  ({
    ...box,
    x: box.left,
    y: box.top,
    width: box.right - box.left,
    height: box.bottom - box.top,
    toJSON: () => box,
  }) as DOMRect

/** What a browser's observer reports: the content box, without padding and border. */
class FakeResizeObserver {
  constructor(private readonly callback: ResizeObserverCallback) {}
  observe(element: Element) {
    const box = element.classList.contains('fam-panel')
      ? SHEET_CONTENT
      : element.classList.contains('fam-tree')
        ? { width: CANVAS.right - CANVAS.left, height: CANVAS.bottom - CANVAS.top }
        : { width: 370, height: 36 }
    const entry = { target: element, contentRect: { ...box, top: 0, left: 0 } }
    queueMicrotask(() => this.callback([entry as never], this as never))
  }
  unobserve() {}
  disconnect() {}
}

describe('the phone minimap and the person sheet', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    SHEET = PEEK
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: /max-width/.test(query),
      media: query,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))
    vi.stubGlobal('ResizeObserver', FakeResizeObserver)
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 390)
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(() => 787)
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: Element,
    ) {
      if (this.classList.contains('fam-panel')) return rect(SHEET)
      if (this.classList.contains('fam-tree')) return rect(CANVAS)
      return rect({ left: 0, top: 0, right: 0, bottom: 0 })
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  /** The tree page with someone selected, so the sheet is up. */
  async function openWithSheet() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/tree', component: TreeView }],
    })
    await router.push(`/tree?focus=${mykola.focus_id}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router], stubs: { transition: false } }, attachTo: document.body },
    )
    await flushPromises()
    // Select someone: the sheet peeks.
    document.querySelectorAll<HTMLButtonElement>('button.fam-node')[1]!.click()
    await flushPromises()
    expect(document.querySelector('.fam-panel')).toBeTruthy()
  }

  /** A pan held down; the returned function lets go. */
  async function pan() {
    const host = document.querySelector('.fam-tree')!
    const send = (type: string, x: number, y: number) =>
      host.dispatchEvent(
        new PointerEvent(type, { bubbles: true, button: 0, pointerId: 1, clientX: x, clientY: y }),
      )
    send('pointerdown', 200, 300)
    send('pointermove', 180, 290)
    send('pointermove', 160, 280)
    await flushPromises()
    return () => send('pointerup', 160, 280)
  }

  it('keeps the minimap’s bottom edge at least 8 px above the peeking sheet during a pan', async () => {
    await openWithSheet()

    // The tree is wider than the phone: a pan wakes the minimap.
    const end = await pan()
    const map = document.querySelector<HTMLElement>('.fam-minimap')!
    expect(map.classList.contains('fam-minimap--awake')).toBe(true)

    const bottomEdge = CANVAS.bottom - Number.parseFloat(map.style.bottom)
    expect(SHEET.top - bottomEdge).toBeGreaterThanOrEqual(8)
    end()
  })

  it('leaves the minimap out while the opened sheet leaves it no room under the toolbar', async () => {
    // "Relatives and more": the sheet reaches up to 70 px under the canvas's top.
    SHEET = { ...PEEK, top: CANVAS.top + 70 }
    await openWithSheet()
    const end = await pan()
    expect(document.querySelector('.fam-minimap')).toBeNull()
    end()
  })
})
