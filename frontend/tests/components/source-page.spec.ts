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

import { ModalCard } from '@inator/ui-kit'
import { setTokensFromResponse } from '../../src/api/client'
import type { SourceRecord } from '../../src/api/contracts'
import SourceView from '../../src/views/sources/SourceView.vue'
import { failOnce, tryAgain } from '../support/loadRetry'
import { MYKOLA, path, requests, S1, sourceS1 } from '../support/sources'

let record: SourceRecord
let deleteReply: () => Response | Promise<Response>

const deletes = () =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === 'DELETE' && path(request.url) === `/sources/${S1}`,
  )

function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => b.textContent?.trim() === label,
  )
}

describe('Source page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    record = sourceS1()
    deleteReply = () => Response.json({ ok: true, citations_deleted: 4 })
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (path(input) !== `/sources/${S1}`) return Response.json({ items: [] })
      if (init?.method === 'DELETE') return deleteReply()
      return Response.json(record)
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/sources', component: { template: '<p>all sources</p>' } },
        { path: '/sources/:id', component: SourceView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit() {
    await router.push(`/sources/${S1}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the source could not be loaded, and shows it after', async () => {
    failOnce(mocks.fetcher, `/sources/${S1}`)
    await visit()
    expect(document.body.textContent).not.toContain('Mykola Kovalenko')
    await tryAgain()
    expect(document.body.textContent).toContain('Mykola Kovalenko')
  })

  // The delete confirmation (the page's scans viewer is a ModalCard too).
  const confirmOpen = () =>
    wrapper!
      .findAllComponents(ModalCard)
      .some((card) => String(card.props('title')).startsWith('Delete') && card.props('show'))

  it('shows what the source shows, by person, with the excerpt', async () => {
    await visit()

    const mykola = [...document.body.querySelectorAll('section')].find((section) =>
      section.querySelector('h2')?.textContent?.includes('Mykola Kovalenko'),
    )!
    expect(mykola.querySelector('a')?.getAttribute('href')).toBe(`/people/${MYKOLA}`)
    expect(mykola.textContent).toContain('Birth · 14 May 1921')
    expect(mykola.textContent).toContain('ark. 45 · Primary')
    expect(mykola.querySelector('blockquote')?.textContent).toContain('Born 14 May')
  })

  // Audit A-P3-3: only the production CSP stopped a `javascript:` link.
  it.each([
    'javascript:alert(1)',
    ' JavaScript:alert(1)',
    'javascript:https://example.org',
    'data:text/html,<script>alert(1)</script>',
    'ftp://example.org/book.pdf',
    'https:/example.org/book',
    'https:foo',
    'https://exa mple.org',
    'www.example.org/book',
  ])('shows the link %s as plain text', async (url) => {
    record.url = url
    await visit()

    const link = [...document.body.querySelectorAll('dt')].find((dt) => dt.textContent === 'Link')!
    const value = link.nextElementSibling!
    expect(value.querySelector('a')).toBeNull()
    expect(value.textContent).toBe(url)
  })

  it.each(['https://example.org/book?page=2', 'http://example.org/book', 'HTTPS://EXAMPLE.ORG/'])(
    'opens the link %s',
    async (url) => {
      record.url = url
      await visit()

      const link = [...document.body.querySelectorAll('dt')].find(
        (dt) => dt.textContent === 'Link',
      )!
      expect(link.nextElementSibling!.querySelector('a')?.getAttribute('href')).toBe(url)
    },
  )

  it("links a fact about an event to the event's page, and only those", async () => {
    const BIRTH = '01a1556d-e000-7000-8000-0000000000e9'
    const fact = record.shows[1]!.facts[0]!
    fact.citation = { ...fact.citation, target: { ...fact.citation.target, event_id: BIRTH } }
    await visit()

    const facts = [...document.body.querySelectorAll('.source-fact__label')]
    const linked = facts.filter((label) => label.querySelector('a'))
    expect(linked.map((label) => label.textContent?.trim())).toEqual(['Birth · 14 May 1921'])
    expect(linked[0]!.querySelector('a')?.getAttribute('href')).toBe(`/events/${BIRTH}`)
  })

  it('names every citation that goes and deletes them with the source', async () => {
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()

    const modal = document.body.querySelector('.n-modal-container, .n-modal')?.textContent ?? ''
    expect(modal).toContain('S1 and its 4 citations go:')
    expect(modal).toContain('Mykola Kovalenko — Birth · 14 May 1921')
    expect(modal).toContain('Mykola Kovalenko — Name · Николай Петровичъ Коваленко')
    // A family's citation shows under both partners and is named once.
    expect(modal).toContain(
      'Hanna Shevchuk, Mykola Kovalenko — Family · Mykola Kovalenko & Hanna Shevchuk',
    )

    buttons('Delete').at(-1)!.click()
    await flushPromises()

    expect(deletes()).toHaveLength(1)
    const params = new URL(deletes()[0]!.url).searchParams
    expect(params.get('with_citations')).toBe('true')
    // Only the citations the confirm named may go: the server refuses another count.
    expect(params.get('citations')).toBe('4')
    expect(router.currentRoute.value.path).toBe('/sources')
  })

  it('deletes an uncited source without with_citations', async () => {
    record = sourceS1({ citations: 0, people: 0, shows: [] })
    deleteReply = () => Response.json({ ok: true, citations_deleted: 0 })
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('S1 goes. Nothing cites it.')

    buttons('Delete').at(-1)!.click()
    await flushPromises()

    expect(new URL(deletes()[0]!.url).searchParams.has('with_citations')).toBe(false)
  })

  it('sends one delete when Delete is pressed twice', async () => {
    let answer: (response: Response) => void = () => {}
    deleteReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    buttons('Delete').at(-1)!.click()
    await flushPromises()
    expect(buttons('Cancel').at(-1)!.disabled).toBe(true)
    answer(Response.json({ ok: true, citations_deleted: 4 }))
    await flushPromises()

    expect(deletes()).toHaveLength(1)
  })

  it('asks again with the new list when the source was cited meanwhile', async () => {
    record = sourceS1({ citations: 0, people: 0, shows: [] })
    deleteReply = () => {
      record = sourceS1()
      return Response.json(
        {
          detail: {
            code: 'source.cited',
            message: 'S1 is cited 4 times',
            params: { citations: 4 },
          },
        },
        { status: 409 },
      )
    }
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    await flushPromises()

    expect(confirmOpen()).toBe(true)
    expect(router.currentRoute.value.path).toBe(`/sources/${S1}`)
    expect(document.body.textContent).toContain('S1 and its 4 citations go:')
  })

  it('says the source is not in the archive for a 404', async () => {
    mocks.fetcher.mockImplementation(async () =>
      Response.json(
        {
          detail: { code: 'source.not_found', message: 'Not found', params: { path: 'source_id' } },
        },
        { status: 404 },
      ),
    )
    await visit()

    expect(document.body.textContent).toContain('Not in the archive')
  })
})
