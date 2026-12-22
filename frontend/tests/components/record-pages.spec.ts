// A record's page shows the record its address names, and no other. Going from one person to
// another (a tap on a relative) kept the first one on the page, under the second one's
// address, while the answer was slow and for good when it failed; on a phone the failure was
// below the screen, so the tap looked like one that did nothing.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client and the app's own router run; only the network under them is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import App from '../../src/App.vue'
import { setTokensFromResponse } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import { dateOf, personEvent, personRecord } from '../support/proofFixtures'
import { sorochyntsi } from '../support/placesUi'
import { path, sourceS1 } from '../support/sources'

const ONE = '01a1556d-0000-7000-8000-00000000000a'
const TWO = '01a1556d-0000-7000-8000-00000000000b'

const me = {
  id: '019f0000-0000-7000-8000-00000000000a',
  username: 'jordan',
  email: null,
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [{ id: 'w1', kind: 'personal', name: 'Personal', role: 'owner' }],
  default_workspace_id: 'w1',
}

const event = (id: string, name: string) => ({
  ...personEvent({
    type: 'burial',
    id,
    label: 'Burial',
    date: dateOf(1931, '14 Feb 1931'),
  } as never),
  participants: [
    {
      person_id: ONE,
      family_id: null,
      role: 'principal',
      position: 0,
      display_name: name,
      preferred: true,
    },
  ],
  families: [],
  citations: [],
  media: [],
})

/** Each kind of page, its two records and what the browser calls them. */
const PAGES = [
  {
    kind: 'people',
    record: (id: string, name: string) => personRecord({ id, display_name: name, names: [] }),
    title: (name: string) => name,
  },
  {
    kind: 'places',
    record: (id: string, name: string) => sorochyntsi({ id, name }),
    title: (name: string) => name,
  },
  {
    kind: 'sources',
    record: (id: string, name: string) => sourceS1({ id, title: name }),
    title: (name: string) => `S1 ${name}`,
  },
  { kind: 'events', record: event, title: (name: string) => `Burial, 14 Feb 1931: ${name}` },
]

let wrapper: ReturnType<typeof mount> | null = null
let answer: (route: string) => Promise<Response> | Response | undefined

beforeEach(() => {
  document.body.innerHTML = ''
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser(me as never)
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const route = path(input)
    const own = answer(route)
    if (own) return own
    if (route === '/auth/me') return Response.json(me)
    if (route === '/me/home-person') return Response.json({ person: null })
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function open(address: string) {
  const { router } = await import('../../src/router')
  await router.push(address)
  wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
  await vi.waitFor(() => expect(document.body.querySelector('main h1')).not.toBeNull())
  return router
}
const page = () => document.body.querySelector('main')!.textContent!.replace(/\s+/g, ' ')
/** The signals of the requests to a route. */
const asked = (route: string) =>
  mocks.fetcher.mock.calls
    .filter(([input]) => path(input) === route)
    .map(([input, init]) => init?.signal ?? (input as Request).signal)
const press = (label: string) =>
  [...document.body.querySelectorAll('main button')]
    .find((button) => button.textContent?.trim() === label)!
    .dispatchEvent(new MouseEvent('click', { bubbles: true }))

describe.each(PAGES)('a page of /$kind', ({ kind, record, title }) => {
  const first = record(ONE, 'Orysia First')
  const second = record(TWO, 'Bohdan Second')

  it('drops the last record at once, says it is loading, then shows the new one', async () => {
    let release = () => {}
    answer = (route) => {
      if (route === `/${kind}/${ONE}`) return Response.json(first)
      if (route === `/${kind}/${TWO}`)
        return new Promise((resolve) => {
          release = () => resolve(Response.json(second))
        })
      return undefined
    }
    const router = await open(`/${kind}/${ONE}`)
    expect(page()).toContain('Orysia First')

    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(page()).not.toContain('Orysia First')
    expect(page()).toContain('Loading…')

    release()
    await flushPromises()
    expect(page()).toContain('Bohdan Second')
  })

  it('says that the new record could not be loaded, and loads it with «Try again»', async () => {
    let down = true
    answer = (route) => {
      if (route === `/${kind}/${ONE}`) return Response.json(first)
      if (route === `/${kind}/${TWO}`)
        return down ? Response.json({ detail: 'down' }, { status: 503 }) : Response.json(second)
      return undefined
    }
    const router = await open(`/${kind}/${ONE}`)
    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(page()).not.toContain('Orysia First')

    down = false
    press('Try again')
    await flushPromises()
    expect(page()).toContain('Bohdan Second')
    expect(page()).not.toContain('Try again')
  })

  it('says so when the record is not in the archive', async () => {
    answer = (route) => {
      if (route === `/${kind}/${ONE}`) return Response.json(first)
      if (route === `/${kind}/${TWO}`)
        return Response.json({ detail: { code: 'x.not_found', message: 'No' } }, { status: 404 })
      return undefined
    }
    const router = await open(`/${kind}/${ONE}`)
    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(page()).toContain('Not in the archive')
    expect(page()).not.toContain('Try again')

    // The next record is there: it does not inherit the answer.
    await router.push(`/${kind}/${ONE}`)
    await flushPromises()
    expect(page()).toContain('Orysia First')
    expect(page()).not.toContain('Not in the archive')
  })

  it('stays with the new record when the last one answers late, and gives that request up', async () => {
    let release = () => {}
    answer = (route) => {
      if (route === `/${kind}/${TWO}`) return Response.json(second)
      if (route === `/${kind}/${ONE}`)
        return new Promise((resolve) => {
          release = () => resolve(Response.json(first))
        })
      return undefined
    }
    const { router } = await import('../../src/router')
    await router.push(`/${kind}/${ONE}`)
    wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
    await vi.waitFor(() => expect(asked(`/${kind}/${ONE}`)).toHaveLength(1))
    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(page()).toContain('Bohdan Second')
    expect(asked(`/${kind}/${ONE}`)[0]?.aborted).toBe(true)
    // A person's family diagram is asked for with them, and given up with them.
    if (kind === 'people') {
      const trees = mocks.fetcher.mock.calls.filter(
        ([input]) => path(input) === '/tree' && String(input).includes(ONE),
      )
      expect(trees.map(([, init]) => init?.signal?.aborted)).toEqual([true])
    }

    release()
    await flushPromises()
    expect(page()).toContain('Bohdan Second')
    expect(router.currentRoute.value.path).toBe(`/${kind}/${TWO}`)
  })

  it('stays as it is under Settings, and is not read again', async () => {
    answer = (route) => (route === `/${kind}/${ONE}` ? Response.json(first) : undefined)
    const router = await open(`/${kind}/${ONE}`)
    await router.push('/settings/archive')
    await flushPromises()
    expect(page()).toContain('Orysia First')
    expect(asked(`/${kind}/${ONE}`)).toHaveLength(1)
  })

  it('is called by the record in the browser, through a dialog over it and a changed query', async () => {
    answer = (route) => {
      if (route === `/${kind}/${ONE}`) return Response.json(first)
      if (route === `/${kind}/${TWO}`) return Response.json(second)
      return undefined
    }
    const router = await open(`/${kind}/${ONE}`)
    expect(document.title).toBe(`${title('Orysia First')} - Familyinator3000`)

    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(document.title).toBe(`${title('Bohdan Second')} - Familyinator3000`)

    await router.push('/settings/archive')
    await flushPromises()
    expect(document.title).toBe('Settings - Familyinator3000')
    await router.push(`/${kind}/${TWO}`)
    await flushPromises()
    expect(document.title).toBe(`${title('Bohdan Second')} - Familyinator3000`)

    await router.replace({ query: { seen: '1' } })
    await flushPromises()
    expect(document.title).toBe(`${title('Bohdan Second')} - Familyinator3000`)

    await router.push('/places')
    await flushPromises()
    expect(document.title).toBe('Places - Familyinator3000')
  })
})

describe('a person who is on the page', () => {
  it('stays, with the failure and «Try again» above, when reading them again fails', async () => {
    let reads = 0
    answer = (route) => {
      if (route === `/people/${ONE}/not-needed` || route !== `/people/${ONE}`) return undefined
      reads += 1
      return reads === 2
        ? Response.json({ detail: 'down' }, { status: 503 })
        : Response.json(personRecord({ id: ONE, display_name: 'Orysia First', names: [] }))
    }
    await open(`/people/${ONE}`)
    wrapper!.findComponent({ name: 'PersonPhotos' }).vm.$emit('changed')
    await flushPromises()
    expect(page()).toContain('Orysia First')

    press('Try again')
    await flushPromises()
    expect(reads).toBe(3)
    expect(page()).toContain('Orysia First')
    expect(page()).not.toContain('Try again')
  })
  const unknown = (id: string, name: string) =>
    personRecord({
      id,
      display_name: name,
      names: [],
      sex: 'unknown',
      suggestions: [{ key: 'sex', kind: 'sex', sex_hint: null, dismissable: true }],
    } as never)

  it('does not come back when the answer to «Keep unknown» is late', async () => {
    let release = () => {}
    answer = (route) => {
      if (route === `/people/${ONE}/not-needed`)
        return new Promise((resolve) => {
          release = () => resolve(Response.json(unknown(ONE, 'Orysia First')))
        })
      if (route === `/people/${ONE}`) return Response.json(unknown(ONE, 'Orysia First'))
      if (route === `/people/${TWO}`)
        return Response.json(personRecord({ id: TWO, display_name: 'Bohdan Second', names: [] }))
      return undefined
    }
    const router = await open(`/people/${ONE}`)
    press('Keep unknown')
    await flushPromises()
    await router.push(`/people/${TWO}`)
    await flushPromises()
    release()
    await flushPromises()
    expect(page()).toContain('Bohdan Second')
    expect(page()).not.toContain('Orysia First')
  })

  /** The three actions on the person page that save at once, and what they are sent to. */
  const ACTIONS: [string, string, () => void | Promise<void>][] = [
    ['Keep unknown', `POST /people/${ONE}/not-needed`, () => void press('Keep unknown')],
    ['Set sex', `PATCH /people/${ONE}`, () => void press('Male')],
    [
      'Set as home person',
      'PUT /me/home-person',
      async () => {
        document.body
          .querySelector<HTMLElement>('.person-head [aria-label="More actions"]')!
          .click()
        await flushPromises()
        ;[...document.body.querySelectorAll<HTMLElement>('[role="menuitem"], button')]
          .find((one) => one.textContent?.trim() === 'Set as home person')!
          .click()
      },
    ],
  ]
  /** ONE and TWO as people; the write answers with `write`. */
  function serve(target: string, write: () => Promise<Response> | Response) {
    const rest = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) =>
      `${init?.method ?? 'GET'} ${path(input)}` === target ? write() : rest(input, init),
    )
    answer = (route) => {
      if (route === `/people/${ONE}`) return Response.json(unknown(ONE, 'Orysia First'))
      if (route === `/people/${TWO}`)
        return Response.json(personRecord({ id: TWO, display_name: 'Bohdan Second', names: [] }))
      return undefined
    }
  }
  const refused = () => Response.json({ detail: 'down' }, { status: 503 })

  describe.each(ACTIONS)('refused «%s»', (_name, target, act) => {
    it('is said on their page, and gone from the next person’s', async () => {
      serve(target, refused)
      const router = await open(`/people/${ONE}`)
      await act()
      await flushPromises()
      expect(page()).toContain('temporarily unavailable')
      await router.push(`/people/${TWO}`)
      await flushPromises()
      expect(page()).toContain('Bohdan Second')
      expect(page()).not.toContain('temporarily unavailable')
    })

    it('is not said on the next person’s page when it comes late', async () => {
      let release = () => {}
      serve(target, () => new Promise((resolve) => (release = () => resolve(refused()))))
      const router = await open(`/people/${ONE}`)
      await act()
      await flushPromises()
      await router.push(`/people/${TWO}`)
      await flushPromises()
      release()
      await flushPromises()
      expect(page()).toContain('Bohdan Second')
      expect(page()).not.toContain('temporarily unavailable')
    })
  })

  it('no longer says that «Keep unknown» was refused once it is saved', async () => {
    let down = true
    serve(`POST /people/${ONE}/not-needed`, () =>
      down
        ? refused()
        : Response.json(personRecord({ id: ONE, display_name: 'Orysia First', names: [] })),
    )
    await open(`/people/${ONE}`)
    press('Keep unknown')
    await flushPromises()
    expect(page()).toContain('temporarily unavailable')
    down = false
    press('Keep unknown')
    await flushPromises()
    expect(page()).toContain('Orysia First')
    expect(page()).not.toContain('temporarily unavailable')
  })
})
