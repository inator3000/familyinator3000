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

import { setTokensFromResponse } from '../../src/api/client'
import type { AttachResult, MissingMediaList, UndecidedMedia } from '../../src/api/contracts'
import MissingMedia from '../../src/components/imports/MissingMedia.vue'
import { path } from '../support/sources'

const ADAM = '019f0000-0000-7000-8000-0000000000e1'
const EVA = '019f0000-0000-7000-8000-0000000000e2'
const PHOTOS = ['019f0000-0000-7000-8000-0000000000a1', '019f0000-0000-7000-8000-0000000000a2']

const target = (
  label: string,
  kind: 'person' | 'event' = 'person',
  detail: string | null = null,
) => ({
  kind,
  id: `id of ${label}`,
  label,
  detail,
  person_id: null,
})
const choice = (entry_id: string, folder: string, ...targets: ReturnType<typeof target>[]) => ({
  entry_id,
  path: `C:\\Photos\\${folder}\\portrait.jpg`,
  title: null as string | null,
  targets,
})

function waiting(count: number, choices = twoChoices()): UndecidedMedia {
  return {
    photos: PHOTOS.slice(0, count).map((id, index) => ({
      id,
      name: 'portrait.jpg',
      title: 'portrait',
      file_name: `portrait-${index + 1}.jpg`,
      content_type: 'image/jpeg',
      thumbnail_url: null,
      preview_url: null,
      file_url: `/api/media/${id}/file`,
    })),
    total: count,
    names: count ? [{ name: 'portrait.jpg', total: choices.length, choices }] : [],
  }
}
const twoChoices = () => [
  choice(ADAM, 'One', target('Adam Kravets')),
  choice(EVA, 'Two', target('Eva Kravets'), target('Marriage · 1947', 'event', 'Eva & Petro')),
]

// Every upload answers with this and is recorded with its form.
let answer: AttachResult
let uploads: FormData[]
class FakeRequest {
  status = 200
  responseText = ''
  upload = {}
  onload = () => {}
  onerror = () => {}
  onabort = () => {}
  open() {}
  setRequestHeader() {}
  abort() {}
  send(form: FormData) {
    uploads.push(form)
    this.responseText = JSON.stringify(answer)
    queueMicrotask(() => this.onload())
  }
}

let missing: MissingMediaList
let undecided: UndecidedMedia
let refusal: string | null

beforeEach(() => {
  document.body.innerHTML = ''
  uploads = []
  refusal = null
  answer = { attached: 0, unmatched: [], refused: [], undecided: ['portrait.jpg'] }
  missing = {
    items: twoChoices().map(({ entry_id, ...entry }) => ({
      ...entry,
      id: entry_id,
      import_id: ADAM,
      reason: 'not_in_upload',
      links: entry.targets.length,
    })),
    total: 2,
    link_total: 3,
  }
  undecided = waiting(0)
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const route = path(input)
    if (route === '/missing-media') return Response.json(missing)
    if (route === '/missing-media/undecided') return Response.json(undecided)
    const chosen = /^\/missing-media\/undecided\/(.+)$/.exec(route)
    if (chosen && init?.method === 'POST') {
      if (refusal) return Response.json({ detail: { code: refusal, message: '' } }, { status: 404 })
      const { entry_ids } = JSON.parse(String(init.body)) as { entry_ids: string[] }
      undecided = {
        ...undecided,
        photos: undecided.photos.filter((photo) => photo.id !== chosen[1]),
        total: undecided.total - 1,
      }
      return Response.json({ attached: entry_ids.length })
    }
    return Response.json({}, { status: 404 })
  })
  vi.stubGlobal('XMLHttpRequest', FakeRequest)
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.unstubAllGlobals()
})

async function open() {
  const page = { template: '<p>page</p>' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:any(.*)*', component: page }],
  })
  wrapper = mount(MissingMedia, {
    props: { version: 0 },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  await flushPromises()
}

const dialog = () =>
  [...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]')].find((found) =>
    document
      .getElementById(found.getAttribute('aria-labelledby') ?? '')
      ?.textContent?.includes('Whose photo is this?'),
  )
const button = (label: RegExp, scope: ParentNode = document.body) =>
  [...scope.querySelectorAll('button')].find((found) =>
    label.test(found.getAttribute('aria-label') ?? found.textContent?.trim() ?? ''),
  )
const boxes = () => [
  ...dialog()!.querySelectorAll<HTMLElement>('input[type="checkbox"], [role="checkbox"]'),
]
// What was chosen: the photo's route and the missing files picked for it.
const picksSent = () =>
  mocks.fetcher.mock.calls
    .filter(([, init]) => init?.method === 'POST')
    .map(([input, init]) => [path(input), JSON.parse(String(init.body)).entry_ids])

async function drop(input: HTMLInputElement, file: File) {
  Object.defineProperty(input, 'files', { value: [file], configurable: true })
  input.dispatchEvent(new Event('change', { bubbles: true }))
  await flushPromises()
}
const photo = (name: string) => new File(['x'], name, { type: 'image/jpeg' })

describe('a photo that fits several missing files', () => {
  it('opens the choice right after the upload, with who and which folder', async () => {
    await open()
    expect(dialog()).toBeUndefined()
    undecided = waiting(1)
    const [input] = document.body.querySelectorAll<HTMLInputElement>(
      'input[type="file"]:not([data-missing-file])',
    )
    await drop(input!, photo('portrait.jpg'))

    const text = dialog()!.textContent!
    expect(text).toContain('Adam Kravets')
    expect(text).toContain('C:\\Photos\\One\\portrait.jpg')
    expect(text).toContain('Eva Kravets, Marriage · 1947 (Eva & Petro)')
    // Nothing ticked: nothing can be attached by accident.
    expect(button(/^Attach/, dialog()!)!.disabled).toBe(true)
    expect(picksSent()).toEqual([])
  })

  it('attaches it to every ticked one and asks about the next photo', async () => {
    undecided = waiting(2)
    await open()
    button(/^Choose$/)!.click()
    await flushPromises()
    expect(dialog()!.textContent).toContain('portrait-1.jpg')
    expect(dialog()!.textContent).toContain('2 photos to go')
    for (const box of boxes()) box.click()
    await flushPromises()
    button(/^Attach to 2$/, dialog()!)!.click()
    await flushPromises()

    expect(picksSent()).toEqual([[`/missing-media/undecided/${PHOTOS[0]}`, [ADAM, EVA]]])
    expect(dialog()!.textContent).toContain('portrait-2.jpg')
    // The ticks were the first photo's.
    expect(button(/^Attach/, dialog()!)!.disabled).toBe(true)
  })

  it('takes «none of these» for an answer', async () => {
    undecided = waiting(1)
    await open()
    button(/^Choose$/)!.click()
    await flushPromises()
    button(/^None of these$/, dialog()!)!.click()
    await flushPromises()
    expect(picksSent()).toEqual([[`/missing-media/undecided/${PHOTOS[0]}`, []]])
    expect(button(/^Choose$/)).toBeUndefined()
  })

  it('skips to the next photo without an answer', async () => {
    undecided = waiting(2)
    await open()
    button(/^Choose$/)!.click()
    await flushPromises()
    button(/^Skip$/, dialog()!)!.click()
    await flushPromises()
    expect(dialog()!.textContent).toContain('portrait-2.jpg')
    expect(picksSent()).toEqual([])
    expect(document.body.textContent).toContain('2 photos fit several missing files')
  })

  it('asks again when someone else decided meanwhile', async () => {
    undecided = waiting(1)
    await open()
    button(/^Choose$/)!.click()
    await flushPromises()
    boxes()[0]!.click()
    await flushPromises()
    refusal = 'missing_media.not_found'
    button(/^Attach$/, dialog()!)!.click()
    await flushPromises()
    expect(dialog()!.textContent).toContain('Something changed meanwhile')
    expect(button(/^Attach/, dialog()!)!.disabled).toBe(true)
  })

  it('finds one of many by a name or a folder', async () => {
    const many = Array.from({ length: 12 }, (_, index) =>
      choice(`entry ${index}`, `Folder${index}`, target(`Person ${index}`)),
    )
    undecided = waiting(1, many)
    await open()
    button(/^Choose$/)!.click()
    await flushPromises()
    expect(boxes()).toHaveLength(12)
    const search = dialog()!.querySelector<HTMLInputElement>('input[type="search"]')!
    search.value = 'folder7'
    search.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    expect(boxes()).toHaveLength(1)
    expect(dialog()!.textContent).toContain('Person 7')
  })
})

it('uploads a file of any name straight to one missing file', async () => {
  answer = { attached: 1, unmatched: [], refused: [], undecided: [] }
  await open()
  button(/^Upload C:\\Photos\\Two\\portrait\.jpg$/)!.click()
  await drop(
    document.body.querySelector<HTMLInputElement>('input[data-missing-file]')!,
    photo('IMG_2041.jpeg'),
  )
  expect(uploads).toHaveLength(1)
  expect(uploads[0]!.get('entry_id')).toBe(EVA)
  expect((uploads[0]!.get('file') as File).name).toBe('IMG_2041.jpeg')
  expect(document.body.textContent).toContain('1 file attached')
})
