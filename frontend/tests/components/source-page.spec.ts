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

import { Modal } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { SourceRecord } from '../../src/api/contracts'
import SourceView from '../../src/views/sources/SourceView.vue'
import { whileAnImportRuns } from '../support/archiveBusy'
import { failOnce, tryAgain } from '../support/loadRetry'
import { MYKOLA, path, requests, S1, sourceS1 } from '../support/sources'
import { signInAs } from '../support/signIn'

let record: SourceRecord
let deleteReply: () => Response | Promise<Response>

const deletes = () =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === 'DELETE' && path(request.url) === `/sources/${S1}`,
  )

/** Buttons by their name: the words on them, or an icon's aria-label. */
function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => (b.getAttribute('aria-label') ?? b.textContent?.trim()) === label,
  )
}

/** A phone: every kit and app media query for a narrow screen matches. */
function phone() {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: /max-width/.test(query),
    media: query,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  }))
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
    signInAs('owner')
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
    vi.unstubAllGlobals()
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

  // The native source delete confirmation.
  const confirmOpen = () =>
    wrapper!
      .findAllComponents(Modal)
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

    const modal = document.body.querySelector('dialog[open]')?.textContent ?? ''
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

  // Edit and Delete sit in the header's corner, as on a place's page.
  describe('header actions', () => {
    const editorOpen = () =>
      wrapper!
        .findAllComponents(Modal)
        .some((card) => card.props('title') === 'Edit S1' && card.props('show'))
    /** The page's own buttons by name, not those of a popup (open or closed). */
    const onPage = (label: string) => buttons(label).filter((b) => !b.closest('dialog'))
    /** The header's «…» on a phone. */
    const more = () => onPage('Source actions')
    /** Picks a row of the open «…» sheet. */
    async function choose(label: string) {
      more()[0]!.click()
      await flushPromises()
      const row = [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
        (item) => item.textContent?.trim() === label,
      )
      if (!row) throw new Error(`no ${label} in the «…» menu`)
      row.click()
      await flushPromises()
    }

    it('offers Edit and Delete beside the title on a desktop, and no «…»', async () => {
      await visit()
      expect(onPage('Edit')).toHaveLength(1)
      expect(onPage('Delete')).toHaveLength(1)
      expect(more()).toHaveLength(0)
      const title = document.body.querySelector('h1')!
      // In the header: before the details list (Repository, Link…), not under it.
      for (const label of ['Edit', 'Delete']) {
        const action = onPage(label)[0]!
        expect(
          title.compareDocumentPosition(action) & Node.DOCUMENT_POSITION_FOLLOWING,
          label,
        ).toBeTruthy()
        expect(
          action.compareDocumentPosition(document.body.querySelector('dl')!) &
            Node.DOCUMENT_POSITION_FOLLOWING,
          label,
        ).toBeTruthy()
      }
    })

    it('opens the editor from Edit', async () => {
      await visit()
      expect(editorOpen()).toBe(false)
      onPage('Edit')[0]!.click()
      await flushPromises()
      expect(editorOpen()).toBe(true)
    })

    it('asks before Delete deletes, and deletes on yes', async () => {
      await visit()
      onPage('Delete')[0]!.click()
      await flushPromises()
      expect(confirmOpen()).toBe(true)
      expect(deletes()).toHaveLength(0)
      buttons('Delete').at(-1)!.click()
      await flushPromises()
      expect(deletes()).toHaveLength(1)
    })

    it('puts Edit and Delete in «…» on a phone: Edit opens the editor', async () => {
      phone()
      await visit()
      expect(onPage('Edit')).toHaveLength(0)
      expect(onPage('Delete')).toHaveLength(0)
      expect(more()).toHaveLength(1)
      await choose('Edit')
      expect(editorOpen()).toBe(true)
    })

    it('asks before «…» › Delete deletes on a phone, and deletes on yes', async () => {
      phone()
      await visit()
      await choose('Delete')
      expect(confirmOpen()).toBe(true)
      expect(deletes()).toHaveLength(0)
      buttons('Delete').at(-1)!.click()
      await flushPromises()
      expect(deletes()).toHaveLength(1)
    })

    it('turns them off while an import runs', async () => {
      await visit()
      await whileAnImportRuns(() => {
        expect(onPage('Edit')[0]!.disabled).toBe(true)
        expect(onPage('Delete')[0]!.disabled).toBe(true)
      })
      await flushPromises()
      expect(onPage('Edit')[0]!.disabled).toBe(false)
    })

    it('turns the phone «…» off while an import runs', async () => {
      phone()
      await visit()
      await whileAnImportRuns(() => {
        expect(more()[0]!.disabled).toBe(true)
      })
    })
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
