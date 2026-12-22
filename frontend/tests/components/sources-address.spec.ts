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

import { FilterToolbar, Select, SelectChip } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import SourcesView from '../../src/views/sources/SourcesView.vue'
import { path, requests, sourceS1 } from '../support/sources'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'
import { signInAs } from '../support/signIn'

const listRequests = () =>
  requests(mocks.fetcher.mock.calls)
    .filter((request) => path(request.url) === '/sources')
    .map((request) => new URL(request.url))

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

describe('Sources and the address', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(async () => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () =>
      Response.json({ items: [sourceS1()], total: 1, has_more: false, next_cursor: null }),
    )
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/sources', component: SourcesView },
        { path: '/sources/:id', component: { template: '<p>source page</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit(address: string) {
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the list could not be loaded, and loads it again', async () => {
    failOnce(mocks.fetcher, '/sources')
    await visit('/sources')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/sources')).toBe(2)
  })

  it('keeps the phone Add source action behind its dialog, where the browser returns the focus', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    await visit('/sources')
    const action = document.body.querySelector<HTMLButtonElement>('.ik-page-action--floating')
    expect(action?.getAttribute('aria-label')).toBe('Add source')
    action!.click()
    await flushPromises()
    expect(document.body.querySelector('dialog[open]')).not.toBeNull()
    expect(action!.isConnected).toBe(true)
  })

  it('searches, filters and sorts by what the address says', async () => {
    await visit('/sources?q=DAPO&kind=church_record&sort=most_cited')

    const sentQuery = listRequests().at(-1)!.searchParams
    expect(sentQuery.get('q')).toBe('DAPO')
    expect(sentQuery.get('kind')).toBe('church_record')
    expect(sentQuery.get('sort')).toBe('most_cited')
  })

  it('follows the address when it changes under the page (back, the menu)', async () => {
    await visit('/sources?kind=census&sort=recently_cited')
    expect(listRequests().at(-1)?.searchParams.get('kind')).toBe('census')

    await router.push('/sources')
    await flushPromises()

    expect(router.currentRoute.value.fullPath).toBe('/sources')
    const sentQuery = listRequests().at(-1)!.searchParams
    expect(sentQuery.has('kind')).toBe(false)
    expect(sentQuery.get('sort')).toBe('title')
  })

  it('writes the kind, the sort and the search back into the address', async () => {
    await visit('/sources')
    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'most_cited')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ sort: 'most_cited' })

    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
    wrapper!.findComponent(Select).vm.$emit('update:modelValue', 'letter')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'letter', sort: 'most_cited' })

    const search = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Search sources"]',
    )
    search!.value = 'Poltava'
    search!.dispatchEvent(new Event('input'))
    await wait(300)
    await flushPromises()

    expect(router.currentRoute.value.query).toEqual({
      q: 'Poltava',
      kind: 'letter',
      sort: 'most_cited',
    })
    expect(listRequests().at(-1)!.searchParams.get('q')).toBe('Poltava')
  })

  it('opens a source from its row', async () => {
    await visit('/sources')
    const row = document.body.querySelector<HTMLElement>('[aria-label^="S1, Metric book"]')
    expect(row?.textContent).toContain('f. 1011, op. 1, spr. 2133 · DAPO')
    expect(row?.textContent).toContain('4 citations')
    // A link: Cmd/Ctrl+click or a middle click opens it in a new tab.
    expect(row?.getAttribute('href')).toBe(`/sources/${sourceS1().id}`)
    row!.click()
    await flushPromises()

    expect(router.currentRoute.value.path).toBe(`/sources/${sourceS1().id}`)
  })
})
