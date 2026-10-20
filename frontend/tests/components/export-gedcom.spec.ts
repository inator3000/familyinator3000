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
    expect(document.body.textContent).toContain('A ZIP with the .ged file and a media folder')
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
