import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it and the save are replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, saved: [] as { name: string; size: number }[] }
})
vi.mock('@inator/ui-kit/runtime', async (original) => ({
  ...(await original<typeof import('@inator/ui-kit/runtime')>()),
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

/** A ZIP's end record with ``comment`` (all an export summary needs). */
function zipWithComment(comment: string): Response {
  const text = new TextEncoder().encode(comment)
  const end = new Uint8Array(22 + text.length)
  const view = new DataView(end.buffer)
  view.setUint32(0, 0x06054b50, true)
  view.setUint16(20, text.length, true)
  end.set(text, 22)
  return new Response(new Blob([new Uint8Array([0x50, 0x4b, 0x03, 0x04]), end]), {
    headers: {
      'content-type': 'application/vnd.familysearch.gedcom+zip',
      'content-disposition': 'attachment; filename="familyinator-2026-10-23.gdz"',
    },
  })
}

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
    mocks.fetcher.mockImplementation(async () => gedzip())
    await open()
    buttons(/^5\.5\.1 for older programs$/)[0]!.click()
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('a ZIP with the .ged file and a media folder')
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    const [request] = requests(mocks.fetcher.mock.calls)
    const url = new URL(request!.url, 'http://local')
    expect(url.pathname).toBe('/api/export/gedcom')
    expect(url.searchParams.get('version')).toBe('5.5.1')
    expect(url.searchParams.get('with_media')).toBe('true')
    expect(mocks.saved).toEqual([{ name: 'familyinator-2026-10-20-gedcom-5.5.1.zip', size: 5 }])
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  // Misaka 19338: «давай в перемикачах, якщо міняється надпис, завжди додавати приписку on/off».
  it('starts each switch note with «On:» or «Off:», as the switch stands', async () => {
    await open()
    const note = (label: string) =>
      [...document.body.querySelectorAll<HTMLElement>('.inator-toggle-field')]
        .find((row) => row.textContent?.includes(label))!
        .querySelector('.inator-toggle-field__description')!
        .textContent!.trim()
    const flip = (label: string) =>
      [...document.body.querySelectorAll<HTMLElement>('.inator-toggle-field')]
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
    mocks.fetcher.mockImplementation(async () =>
      zipWithComment('Familyinator3000 export: photo locations removed.'),
    )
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
    const [first, second] = requests(mocks.fetcher.mock.calls).map(
      (request) => new URL(request.url, 'http://local').searchParams,
    )
    expect([first!.get('with_media'), first!.get('keep_locations')]).toEqual(['true', 'false'])
    expect([second!.get('with_media'), second!.get('keep_locations')]).toEqual(['true', 'true'])
  })

  it('stays open to name the photos left out of the ZIP', async () => {
    mocks.fetcher.mockImplementation(async () =>
      zipWithComment(
        'Familyinator3000 export: photo locations removed; 2 photos left out because their ' +
          'location could not be removed safely ("Keep photo locations" includes them):' +
          '\nmedia/a.jpg\nmedia/b.jpg',
      ),
    )
    await open()
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    expect(mocks.saved).toEqual([{ name: 'familyinator-2026-10-23.gdz', size: expect.any(Number) }])
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    expect(document.body.textContent).toContain(
      'Saved without 2 photos: their location could not be removed safely. ' +
        '"Keep photo locations" includes them.',
    )
    const names = [...document.body.querySelectorAll('.export-left li')].map((li) => li.textContent)
    expect(names).toEqual(['media/a.jpg', 'media/b.jpg'])
    buttons(/^Close$/)[0]!.click()
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  it.each([
    ['all named in the comment', 12, '', "and 2 more, named in the ZIP's comment"],
    ['a list too long for the comment', 300, '\n…', 'and 290 more'],
  ])('shows the first ten names of %s', async (_case, count, tail, line) => {
    const listed = Array.from({ length: 12 }, (_, at) => `media/${at}.jpg`)
    mocks.fetcher.mockImplementation(async () =>
      zipWithComment(
        `Familyinator3000 export: photo locations removed; ${count} photos left out because their ` +
          `location could not be removed safely ("Keep photo locations" includes them):` +
          `\n${listed.join('\n')}${tail}`,
      ),
    )
    await open()
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()
    buttons(/^Download$/)[0]!.click()
    await flushPromises()
    const names = [...document.body.querySelectorAll('.export-left li')].map((li) => li.textContent)
    expect(names).toEqual([...listed.slice(0, 10), line])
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
