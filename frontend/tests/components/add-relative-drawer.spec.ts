import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import { pressOutside } from '../support/modal'

const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const HANNA_FAMILY = '01a1556d-0000-7000-8000-00000000000a'
const OTHER_FAMILY = '01a1556d-0000-7000-8000-00000000000b'

const summary = (id: string, given: string, surname: string) => ({
  id,
  display_name: `${given} ${surname}`,
  given,
  surname,
  birth_surname: surname,
  patronymic: null,
  other_names: [],
  sex: 'female',
  living: false,
  lifespan: '1926–2009',
  birth: null,
  death: null,
  approx: false,
  conflict: false,
  conflicts: [],
  occupation: null,
  age: null,
  age_at_death: null,
  updated_at: '2026-10-19T00:00:00Z',
})
const family = (id: string, partner: ReturnType<typeof summary>) => ({
  family_id: id,
  kind: 'married',
  partner,
  marriage: null,
  divorce: null,
  ended: false,
  children: [],
})

let relativeReply: () => Response | Promise<Response>
let anchorExtra: Record<string, unknown> = {}
let found: ReturnType<typeof summary>[] = []

function path(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return new URL(url, 'https://family.example.test').pathname.replace(/^\/api/, '')
}

function sent(): Request[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input, init]) =>
        new Request(
          new URL(
            String(input instanceof Request ? input.url : input),
            'https://family.example.test',
          ),
          init,
        ),
    )
    .filter((request) => request.method === 'POST')
}

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

async function type(placeholder: string, value: string) {
  const input = document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
  if (!input) throw new Error(`no ${placeholder} field`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

describe('Add a relative', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    anchorExtra = {}
    found = []
    relativeReply = () =>
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: {},
        },
        { status: 201 },
      )
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      if (route === '/me/home-person')
        return Response.json({ person: summary(MYKOLA, 'Mykola', 'Kovalenko') })
      if (route === '/people')
        return Response.json({ items: found, total: 20, has_more: false, next_cursor: null })
      if (route === `/people/${MYKOLA}` && (init?.method ?? 'GET') === 'GET') {
        return Response.json({
          ...summary(MYKOLA, 'Mykola', 'Kovalenko'),
          relatives: {
            parents: [],
            siblings: [],
            step_parents: [],
            families: [
              family(HANNA_FAMILY, summary('h', 'Hanna', 'Shevchuk')),
              family(OTHER_FAMILY, summary('l', 'Liudmyla', 'Sydorenko')),
            ],
          },
          ...anchorExtra,
        })
      }
      if (route === `/people/${MYKOLA}/relatives`) return relativeReply()
      return Response.json({})
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
  })

  async function open(relation: 'child' | 'parent' = 'child') {
    wrapper = mount(AddPersonDrawer, {
      attachTo: document.body,
      props: {
        show: false,
        target: { anchor: { id: MYKOLA, name: 'Mykola Kovalenko' }, relation },
      },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  it('asks which family a child of someone with two partners joins, and sends it', async () => {
    await open()
    expect(button('With Hanna Shevchuk')).toBeTruthy()
    button('With Liudmyla Sydorenko').click()
    await flushPromises()
    await type('e.g. Mykola', 'Ivan')
    await type('14 May 1921, abt. 1890', 'abt. 1958')
    button('Save').click()
    await flushPromises()

    const [request, ...more] = sent()
    expect(more).toEqual([])
    expect(new URL(request!.url).pathname).toBe(`/api/people/${MYKOLA}/relatives`)
    const body = await request!.json()
    expect(body).toMatchObject({
      relation: 'child',
      child_relation: 'birth',
      family_id: OTHER_FAMILY,
      person: { names: [{ type: 'birth', given: 'Ivan' }], birth: { date: { text: 'abt. 1958' } } },
    })
    expect(wrapper!.emitted('saved')?.[0]?.[0]).toMatchObject({ given: 'Ivan' })
  })

  it('offers no Step child relation, and says where a step-parent goes', async () => {
    await open('parent')
    for (const label of ['Birth', 'Adopted', 'Foster']) expect(button(label)).toBeTruthy()
    expect(() => button('Step')).toThrow()
    const hint = "A step-parent is a parent's partner: add them on that parent's page."
    expect(document.body.textContent).toContain(hint)
    wrapper!.unmount()
    await open('child')
    expect(() => button('Step')).toThrow()
    expect(document.body.textContent).not.toContain(hint)
  })

  it('shows the server’s date message on the Born field and keeps the sheet open', async () => {
    relativeReply = () =>
      Response.json(
        {
          detail: [
            {
              loc: ['body', 'person', 'birth', 'date'],
              msg: "Value error, start.month: Unknown month 'Mai'",
            },
          ],
        },
        { status: 422 },
      )
    await open()
    await type('e.g. Mykola', 'Ivan')
    await type('14 May 1921, abt. 1890', '14 Mai 1958')
    button('Save').click()
    await flushPromises()

    expect(document.body.textContent).toContain("Unknown month 'Mai'")
    expect(wrapper!.emitted('saved')).toBeUndefined()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })

  it('sends one request when the form is submitted twice while saving', async () => {
    let answer: (response: Response) => void = () => {}
    relativeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('e.g. Mykola', 'Ivan')
    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    button('Save').click()
    await flushPromises()
    answer(
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: {},
        },
        { status: 201 },
      ),
    )
    await flushPromises()

    expect(sent()).toHaveLength(1)
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('leaves a sheet reopened during a save alone when the earlier answer lands', async () => {
    let answer: (response: Response) => void = () => {}
    relativeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    await type('e.g. Mykola', 'Petro')
    answer(
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: {},
        },
        { status: 201 },
      ),
    )
    await flushPromises()

    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    expect(
      document.body.querySelector<HTMLInputElement>('input[placeholder="e.g. Mykola"]')?.value,
    ).toBe('Petro')
  })

  it('keeps an earlier save’s 422 off a reopened sheet', async () => {
    let answer: (response: Response) => void = () => {}
    relativeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('e.g. Mykola', 'Ivan')
    await type('14 May 1921, abt. 1890', '14 Mai 1958')
    button('Save').click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    answer(
      Response.json(
        {
          detail: [
            {
              loc: ['body', 'person', 'birth', 'date'],
              msg: "Value error, start.month: Unknown month 'Mai'",
            },
          ],
        },
        { status: 422 },
      ),
    )
    await flushPromises()

    expect(document.body.textContent).not.toContain("Unknown month 'Mai'")
  })

  it('cannot be dismissed while saving', async () => {
    let answer: (response: Response) => void = () => {}
    relativeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()

    expect(document.body.querySelector('.n-base-close')).toBeNull()
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
    )
    pressOutside()
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    answer(
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: {},
        },
        { status: 201 },
      ),
    )
    await flushPromises()
  })

  it('sends Auto as a null living_override and a hand-set value as it is', async () => {
    await open()
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()
    expect(await sent()[0]!.json()).toMatchObject({ person: { living_override: null } })

    mocks.fetcher.mockClear()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    await type('e.g. Mykola', 'Ivan')
    button('Deceased').click()
    await flushPromises()
    button('Save').click()
    await flushPromises()
    expect(await sent()[0]!.json()).toMatchObject({ person: { living_override: false } })
  })

  it('says what Auto will make of a new parent, and a typed death date wins', async () => {
    anchorExtra = {
      oldest_line: {
        person: { id: MYKOLA, display_name: 'Mykola Kovalenko' },
        year: 1921,
        date: '1921',
        latest: '1921-12-31',
        generations: 0,
      },
    }
    await open('parent')
    expect(document.body.textContent).toContain('Deceased — child Mykola Kovalenko born 1921')
    await type('bef. 1920, 1941–1945', '1944')
    expect(document.body.textContent).toContain('Deceased — death date given')
    expect(button('Auto').getAttribute('aria-checked')).toBe('true')
  })

  it('says a linked partner already has a family with them and offers to open it', async () => {
    const existing = '01a1556d-0000-7000-8000-0000000000f9'
    found = [summary('01a1556d-0000-7000-8000-0000000000a9', 'Natalia', 'Petrenko')]
    relativeReply = () =>
      Response.json(
        {
          detail: {
            code: 'family.duplicate_pair',
            message: 'These two people are already partners in another family',
            params: { family_id: existing, path: 'person_id' },
          },
        },
        { status: 409 },
      )
    vi.useFakeTimers()
    await open()
    button('Partner').click()
    button('Existing person').click()
    await flushPromises()
    await type('Search by name, any script', 'Nat')
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    button('Natalia Petrenko1926–2009').click()
    await flushPromises()
    button('Save').click()
    await flushPromises()

    const field = [...document.body.querySelectorAll('fieldset')].find((set) =>
      set.querySelector('legend')?.textContent?.includes('Person'),
    )!
    expect(field.textContent).toContain('These two are already partners in another family.')
    button('Open the existing family').click()
    await flushPromises()
    expect(wrapper!.emitted('openFamily')).toEqual([[existing]])
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  it('puts a graph rule on a new parent in words', async () => {
    relativeReply = () =>
      Response.json(
        {
          detail: {
            code: 'family.full',
            message: "The person's birth family already has two parents",
            params: { family_id: HANNA_FAMILY },
          },
        },
        { status: 409 },
      )
    await open()
    button('Parent').click()
    await flushPromises()
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()

    expect(document.body.textContent).toContain('Their birth family already has two parents.')
    expect(document.body.textContent).not.toContain('Open the existing family')
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })
})
