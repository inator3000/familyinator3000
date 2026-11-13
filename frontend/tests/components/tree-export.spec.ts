import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, error: vi.fn() }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: mocks.error, warning: vi.fn() }),
}))
// Text widths as the unit spec takes them: every character 0.6 em wide.
vi.mock('../../src/lib/treeExportFiles', async (original) => ({
  ...(await original<typeof import('../../src/lib/treeExportFiles')>()),
  canvasMeasure: async () => (text: string, font: string) =>
    Array.from(text).length * Number(/([\d.]+)px/.exec(font)![1]) * 0.6,
}))

import type { Tree } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import TreeExportDialog from '../../src/components/TreeExportDialog.vue'
import { Toaster, clearToasts } from '@inator/ui-kit/v2'
let toaster: ReturnType<typeof mount> | null = null
import { localDay } from '../../src/lib/dates'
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

/** The focus's lifespan as the server writes it; null keeps the fixture's. */
let focusLifespan: string | null = null

async function reply(input: unknown): Promise<Response> {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/me/tree-settings') return Response.json(SETTINGS)
  if (url.pathname === '/api/tree')
    return Response.json({
      ...mykola,
      mode: 'direct',
      total: mykola.people.length,
      people: mykola.people.map((person) =>
        person.id === mykola.focus_id && focusLifespan
          ? { ...person, lifespan: focusLifespan }
          : person,
      ),
    })
  return Response.json({ detail: 'not here' }, { status: 404 })
}

/** What the page handed to the browser's download: the file's name and its contents. */
let saved: { name: string; blob: Blob }[]
let blobs: Blob[]

const button = (text: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
    (item) => item.textContent?.trim() === text,
  )
const dialog = () =>
  [...document.body.querySelectorAll('dialog[open]')].find((item) =>
    item.textContent?.includes('Export image'),
  )
/** The toolbar's icon button (Misaka 18778): right after View on both widths. */
const exportButton = () =>
  document.body.querySelector<HTMLButtonElement>('button[aria-label="Export image"]')
const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } }).happyDOM

describe('exporting the tree', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    clearToasts()
    toaster = mount(Toaster, { attachTo: document.body })
    mocks.fetcher.mockReset()
    mocks.error.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    saved = []
    blobs = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
      blobs.push(blob as Blob)
      return `blob:export-${blobs.length}`
    })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      const index = Number(this.href.split('-').pop()) - 1
      saved.push({ name: this.download, blob: blobs[index]! })
    })
  })

  afterEach(() => {
    toaster?.unmount()
    toaster = null
    clearToasts()
    wrapper?.unmount()
    wrapper = null
    happy.setViewport({ width: 1024, height: 768 })
  })

  async function openTree() {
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
  }

  async function openExport() {
    await openTree()
    exportButton()!.click()
    await vi.waitFor(() => expect(dialog()).toBeTruthy())
  }

  for (const [width, height, view] of [
    [1280, 800, 'View'],
    [390, 844, 'Tree view'],
  ] as const) {
    it(`opens from the toolbar's Export image button at ${width} px, not from View`, async () => {
      happy.setViewport({ width, height })
      await openTree()
      // View no longer offers it.
      const viewButton = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
        (item) => item.textContent?.trim() === view || item.getAttribute('aria-label') === view,
      )!
      viewButton.click()
      await vi.waitFor(() => expect(viewButton.getAttribute('aria-expanded')).toBe('true'))
      const viewWindow = [...document.body.querySelectorAll('[role="dialog"], dialog[open]')].find(
        (item) => item.textContent?.includes('Which relatives'),
      )!
      expect(viewWindow).toBeTruthy()
      expect(viewWindow.textContent).not.toContain('Export image')
      expect(dialog()).toBeUndefined()

      exportButton()!.click()
      await vi.waitFor(() => expect(dialog()).toBeTruthy())
    })
  }

  // Misaka 19338: the «Photos» note says which state it describes (main showed the Off note
  // while the switch was on).
  it('starts the Photos note with «On:» or «Off:», as the switch stands', async () => {
    await openExport()
    const row = [...dialog()!.querySelectorAll<HTMLElement>('.ik-toggle-field')].find((field) =>
      field.textContent?.includes('Photos'),
    )!
    const note = () => row.querySelector('.ik-toggle-field__description')!.textContent!.trim()
    const toggle = row.querySelector<HTMLElement>('[role="switch"]')!
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    expect(note()).toBe('On: each card shows its photo; a bigger file.')
    toggle.click()
    await flushPromises()
    expect(note()).toBe('Off: a smaller file, with the placeholder in each card.')
  })

  it('downloads an SVG of the drawn tree named after the focus', async () => {
    await openExport()

    button('Export')!.click()
    await vi.waitFor(() => expect(saved).toHaveLength(1))
    const [file] = saved
    // The focus is "Mykola Petrovych Kovalenko".
    expect(file!.name).toBe(`family-tree-mykola-petrovych-kovalenko-${localDay()}.svg`)
    expect(file!.blob.type).toBe('image/svg+xml')
    const svg = await file!.blob.text()
    for (const person of mykola.people) expect(svg).toContain(`data-person="${person.id}"`)
    expect(svg).toContain('Mykola Petrovych Kovalenko — family tree')
    await vi.waitFor(() => expect(dialog()).toBeUndefined())
    expect(document.body.textContent).not.toContain('Couldn’t export the tree. Try again.')
  })

  it('gives the cards the years’ second row when a lifespan needs one, as the page does', async () => {
    /** The focus card in the downloaded SVG: its frame's height and its text rows. */
    async function focusCard() {
      await openExport()
      button('Export')!.click()
      await vi.waitFor(() => expect(saved).toHaveLength(1))
      const doc = new DOMParser().parseFromString(await saved[0]!.blob.text(), 'image/svg+xml')
      const card = doc.querySelector(`g.card[data-person="${mykola.focus_id}"]`)!
      const height = Number(card.querySelector('rect')!.getAttribute('height'))
      const rows = [...card.querySelectorAll('text')].map((text) => text.textContent ?? '')
      wrapper?.unmount()
      wrapper = null
      document.body.innerHTML = ''
      saved = []
      return { height, rows }
    }
    focusLifespan = null
    const short = await focusCard()
    focusLifespan = 'calc. 1799/1801–bef. 1852'
    const long = await focusCard()
    focusLifespan = null
    expect(long.height - short.height).toBe(12)
    expect(long.rows).toContain('c.1799/1801–')
    expect(long.rows).toContain('<1852')
    expect(long.rows.join(' ')).not.toContain('…')
  })

  it('says so and stays open when the file cannot be made', async () => {
    await openExport()
    vi.mocked(URL.createObjectURL).mockImplementationOnce(() => {
      throw new Error('no memory')
    })
    button('Export')!.click()
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain('Couldn’t export the tree. Try again.'),
    )
    expect(saved).toHaveLength(0)
    expect(dialog()).toBeTruthy()
  })

  /** A couple with `count` children: one row as wide as the children. */
  function brood(count: number): Tree {
    const person = (id: string, generation: number) => ({
      id,
      generation,
      sex: 'male',
      given: id,
      display_name: id,
      lifespan: '',
    })
    const kids = Array.from({ length: count }, (_, i) => `kid${i}`)
    return {
      focus_id: 'father',
      up: null,
      down: null,
      people: [person('father', 0), person('mother', 0), ...kids.map((id) => person(id, 1))],
      families: [
        {
          id: 'f',
          partner1_id: 'father',
          partner2_id: 'mother',
          children: kids.map((id, position) => ({
            person_id: id,
            position,
            relation1: 'birth',
            relation2: 'birth',
          })),
          marriage: null,
          divorce: null,
          ended: false,
        },
      ],
      missing_parents: [],
      more_up: [],
      more_down: [],
    } as unknown as Tree
  }

  it('warns before a PNG too wide to stay sharp, and only for the PNG', async () => {
    const note = () => document.body.textContent?.includes('too wide for a sharp PNG')
    const radio = (label: string) =>
      [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].find(
        (item) => item.textContent?.trim() === label,
      )!
    const look = { fields: [], avatar: 'small', style: 'side' } as const
    for (const [count, wide] of [
      [6, false],
      [130, true],
    ] as const) {
      document.body.innerHTML = ''
      wrapper = mount(TreeExportDialog, {
        props: {
          show: true,
          tree: brood(count),
          look,
          compact: false,
          newerOnTop: false,
          sides: false,
        },
        global: { stubs: { transition: false } },
        attachTo: document.body,
      })
      await flushPromises()
      expect(note()).toBe(false)
      radio('PNG').click()
      await flushPromises()
      expect(note(), `${count} children`).toBe(wide)
      radio('SVG').click()
      await flushPromises()
      expect(note()).toBe(false)
      wrapper.unmount()
      wrapper = null
    }
  })
})
