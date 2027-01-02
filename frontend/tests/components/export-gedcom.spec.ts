import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it and the save are replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, saved: [] as { name: string; size: number }[] }
})
vi.mock('@inator3000/ui-kit/runtime', async (original) => ({
  ...(await original<typeof import('@inator3000/ui-kit/runtime')>()),
  downloadBlob: (blob: Blob, name: string) => mocks.saved.push({ name, size: blob.size }),
}))

import { setTokensFromResponse } from '../../src/api/client'
import ExportGedcomDialog from '../../src/components/imports/ExportGedcomDialog.vue'
import { requests } from '../support/sources'

function buttons(label: RegExp): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter((b) =>
    label.test(b.textContent?.replace(/\s+/g, ' ').trim() ?? ''),
  )
}

function gedzip(): Response {
  return new Response(new Blob(['PK…']), {
    headers: {
      'content-type': 'application/zip',
      'content-disposition':
        'attachment; filename="familyinator-2026-10-20-gedcom-5.5.1.zip"; ' +
        "filename*=UTF-8''familyinator-2026-10-20-gedcom-5.5.1.zip",
    },
  })
}

const LEFT_OUT = '/api/export/photos-left-out'
const leftOut = (number: number, reason: 'fixed' | 'unreadable' | 'unavailable' = 'fixed') => ({
  id: `photo-${number}`,
  title: `Photo ${number}`,
  file_name: `${number}.jpg`,
  content_type: 'image/jpeg',
  thumbnail_url: null,
  preview_url: null,
  file_url: `/api/media/photo-${number}/file`,
  reason,
})

/** The server's check of the photos, page by page, and the export itself. */
function answer(...pages: ReturnType<typeof leftOut>[][]) {
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const url = new URL(String(input instanceof Request ? input.url : input), 'http://local')
    if (url.pathname !== LEFT_OUT) return gedzip()
    const page = Number(url.searchParams.get('after') ?? 0)
    return Response.json({
      photos: (pages[page] ?? []).filter(
        (file) =>
          url.searchParams.get('keep_locations') !== 'true' || file.reason === 'unavailable',
      ),
      checked: 10,
      total: 10 * Math.max(pages.length, 1),
      next: page + 1 < pages.length ? String(page + 1) : null,
    })
  })
}

const exportsAsked = () =>
  requests(mocks.fetcher.mock.calls)
    .map((request) => new URL(request.url, 'http://local'))
    .filter((url) => url.pathname === '/api/export/gedcom')

describe('the GEDCOM export dialog', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.saved.length = 0
    mocks.fetcher.mockReset()
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    wrapper = mount(ExportGedcomDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
  }

  it('asks for the version and photos picked and saves the file under its name', async () => {
    answer()
    await open()
    buttons(/^5\.5\.1 for older programs$/)[0]!.click()
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('a ZIP with the .ged file and a media folder')
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    const url = exportsAsked()[0]!
    expect(url.searchParams.get('version')).toBe('5.5.1')
    expect(url.searchParams.get('with_media')).toBe('true')
    expect(mocks.saved).toEqual([{ name: 'familyinator-2026-10-20-gedcom-5.5.1.zip', size: 5 }])
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  // A switch whose note changes with it always says which state the note describes.
  it('starts each switch note with «On:» or «Off:», as the switch stands', async () => {
    await open()
    const note = (label: string) =>
      [...document.body.querySelectorAll<HTMLElement>('.ik-toggle-field')]
        .find((row) => row.textContent?.includes(label))!
        .querySelector('.ik-toggle-field__description')!
        .textContent!.trim()
    const flip = (label: string) =>
      [...document.body.querySelectorAll<HTMLElement>('.ik-toggle-field')]
        .find((row) => row.textContent?.includes(label))!
        .querySelector<HTMLElement>('[role="switch"]')!
        .click()

    expect(note('Include photos and scans')).toBe(
      'Off: one .ged file (UTF-8), without the photos and scans.',
    )
    flip('Include photos and scans')
    await flushPromises()
    expect(note('Include photos and scans')).toMatch(/^On: a GEDZIP \(\.gdz\)/)
    buttons(/^5\.5\.1 for older programs$/)[0]!.click()
    await flushPromises()
    expect(note('Include photos and scans')).toMatch(/^On: a ZIP with the \.ged file/)

    expect(note('Keep photo locations')).toBe(
      "Off: photos in the ZIP don't say where they were taken (GPS).",
    )
    flip('Keep photo locations')
    await flushPromises()
    expect(note('Keep photo locations')).toBe(
      'On: photos in the ZIP keep where they were taken (GPS).',
    )
  })

  it('takes photo locations out unless the user keeps them', async () => {
    answer()
    await open()
    expect(document.body.textContent).not.toContain('Keep photo locations')
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('Keep photo locations')
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toEqual([[false]])

    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    const switches = document.body.querySelectorAll<HTMLElement>('[role="switch"]')
    expect(switches).toHaveLength(2)
    switches[1]!.click()
    await flushPromises()
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    const [first, second] = exportsAsked().map((url) => url.searchParams)
    expect([first!.get('with_media'), first!.get('keep_locations')]).toEqual(['true', 'false'])
    expect([second!.get('with_media'), second!.get('keep_locations')]).toEqual(['true', 'true'])
  })

  const include = async () => {
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
  }
  const press = async (label: RegExp) => {
    buttons(label)[0]!.click()
    await flushPromises()
  }

  it('names the photos it would leave out, and why, before it downloads anything', async () => {
    answer([leftOut(1)], [], [leftOut(2, 'unreadable')])
    await open()
    await include()
    await press(/^Download$/)

    expect(exportsAsked()).toEqual([])
    expect(document.body.textContent).toContain('2 photos stay out of this export')
    const rows = [...document.body.querySelectorAll('[aria-label="Photos left out"] li')]
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringMatching(/Photo 1.*cannot be changed safely/),
      expect.stringMatching(/Photo 2.*damaged/),
    ])

    await press(/^Download without them$/)
    expect(exportsAsked().map((url) => url.searchParams.get('keep_locations'))).toEqual(['false'])
    expect(mocks.saved).toHaveLength(1)
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  it.each([false, true])('warns about offline files with keep locations %s', async (keep) => {
    answer([leftOut(1, 'unavailable')])
    await open()
    await include()
    if (keep) {
      document.body.querySelectorAll<HTMLElement>('[role="switch"]')[1]!.click()
      await flushPromises()
    }
    await press(/^Download$/)
    expect(exportsAsked()).toEqual([])
    expect(document.querySelector('[aria-label="Files left out"]')).not.toBeNull()
    expect(document.body.textContent).toContain('The original file is unavailable')
    expect(document.body.textContent).not.toContain('turn on')
    await press(/^Download without it$/)
    expect(exportsAsked()[0]?.searchParams.get('keep_locations')).toBe(String(keep))
  })

  it('goes back, for instance to export with the locations', async () => {
    answer([leftOut(1)])
    await open()
    await include()
    await press(/^Download$/)
    expect(document.body.textContent).toContain('1 photo stays out of this export')
    await press(/^Back$/)
    expect(mocks.saved).toEqual([])
    document.body.querySelectorAll<HTMLElement>('[role="switch"]')[1]!.click()
    await flushPromises()
    await press(/^Download$/)
    expect(exportsAsked().map((url) => url.searchParams.get('keep_locations'))).toEqual(['true'])
    expect(mocks.saved).toHaveLength(1)
  })

  it('stops looking when cancelled and stays open', async () => {
    let asked = 0
    mocks.fetcher.mockImplementation(
      (_input: unknown, init?: RequestInit) =>
        new Promise((resolve, reject) => {
          asked += 1
          if (asked === 1)
            resolve(Response.json({ photos: [], checked: 10, total: 40, next: 'photo-10' }))
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError')),
          )
        }),
    )
    await open()
    await include()
    await press(/^Download$/)
    expect(document.body.textContent).toContain('Checking photos for locations: 10 of 40')
    await press(/^Cancel$/)
    expect(document.body.textContent).not.toContain('Checking photos')
    expect(document.body.textContent).toContain('Export GEDCOM')
    expect(exportsAsked()).toEqual([])
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })

  it('says why an export failed and saves nothing', async () => {
    mocks.fetcher.mockImplementation(async () =>
      Response.json({ detail: { message: 'Something broke' } }, { status: 500 }),
    )
    await open()
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('Try again in a moment')
    expect(mocks.saved).toEqual([])
  })

  it('does not save a download that arrives after the dialog was closed', async () => {
    let answer: (response: Response) => void = () => {}
    mocks.fetcher.mockImplementation(() => new Promise<Response>((resolve) => (answer = resolve)))
    await open()
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    answer(gedzip())
    await flushPromises()
    expect(mocks.saved).toEqual([])
  })
})
