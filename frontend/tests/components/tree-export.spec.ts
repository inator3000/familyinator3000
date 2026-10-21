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

import { setTokensFromResponse } from '../../src/api/client'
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

/** What the page handed to the browser's download: the file's name and its contents. */
let saved: { name: string; blob: Blob }[]
let blobs: Blob[]

const button = (text: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
    (item) => item.textContent?.trim() === text,
  )
const dialog = () =>
  [...document.body.querySelectorAll('[role="dialog"]')].find((item) =>
    item.textContent?.includes('Export image'),
  )

describe('exporting the tree', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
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
    wrapper?.unmount()
    wrapper = null
  })

  async function openExport() {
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
    button('View')!.click()
    await flushPromises()
    button('Export image')!.click()
    await flushPromises()
    await new Promise((done) => setTimeout(done, 50))
  }

  it('opens from View and downloads an SVG of the drawn tree named after the focus', async () => {
    await openExport()
    expect(dialog()).toBeTruthy()
    // The View popover gives way to the dialog.
    expect(button('Export image')).toBeUndefined()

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
    expect(mocks.error).not.toHaveBeenCalled()
  })

  it('says so and stays open when the file cannot be made', async () => {
    await openExport()
    vi.mocked(URL.createObjectURL).mockImplementationOnce(() => {
      throw new Error('no memory')
    })
    button('Export')!.click()
    await vi.waitFor(() =>
      expect(mocks.error).toHaveBeenCalledWith('Couldn’t export the tree. Try again.'),
    )
    expect(saved).toHaveLength(0)
    expect(dialog()).toBeTruthy()
  })
})
