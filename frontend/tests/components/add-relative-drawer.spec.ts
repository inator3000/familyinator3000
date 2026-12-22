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
import { Select as FormSelect } from '@inator3000/ui-kit/v2'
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
const family = (
  id: string,
  partner: ReturnType<typeof summary> | null,
  extra: Record<string, unknown> = {},
) => ({
  family_id: id,
  kind: 'married',
  partner,
  marriage: null,
  divorce: null,
  ended: false,
  children: [],
  ...extra,
})
const married = (year: number) => ({
  event_id: `m-${year}`,
  date: { display: String(year), sort_key: year * 10000 },
  place: null,
  place_text: null,
})
const HANNA = summary('01a1556d-0000-7000-8000-0000000000a1', 'Hanna', 'Shevchuk')
const LIUDMYLA = summary('01a1556d-0000-7000-8000-0000000000a2', 'Liudmyla', 'Sydorenko')

let relativeReply: () => Response | Promise<Response>
let anchorExtra: Record<string, unknown> = {}
let found: ReturnType<typeof summary>[] = []
let partnerFamilies: ReturnType<typeof family>[] = []
let nameHints: Record<string, unknown> = { given: [], patronymic: [], surname: [] }
const hintQueries: Record<string, string>[] = []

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
    partnerFamilies = [family(HANNA_FAMILY, HANNA), family(OTHER_FAMILY, LIUDMYLA)]
    nameHints = { given: [], patronymic: [], surname: [] }
    hintQueries.length = 0
    relativeReply = () =>
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: { warnings: [] },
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
            families: partnerFamilies,
          },
          ...anchorExtra,
        })
      }
      if (route === `/people/${MYKOLA}/relatives`) return relativeReply()
      if (route === `/people/${MYKOLA}/name-suggestions`) {
        const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
        hintQueries.push(Object.fromEntries(url.searchParams))
        return Response.json(nameHints)
      }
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

  async function open(relation: 'child' | 'parent' | 'partner' | 'sibling' = 'child') {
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

  const otherParent = () => wrapper!.findComponent(FormSelect)
  const otherParentLabels = () =>
    (otherParent().props('options') as { label: string }[]).map((option) => option.label)
  async function chooseOtherParent(label: string) {
    const options = otherParent().props('options') as { label: string; value: string }[]
    const option = options.find((item) => item.label === label)
    if (!option) throw new Error(`no ${label} option`)
    otherParent().vm.$emit('update:modelValue', option.value)
    await flushPromises()
  }
  async function saveIvan() {
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()
    const [request, ...more] = sent()
    expect(more).toEqual([])
    return request!.json()
  }

  it('asks for the other parent of a child: each partner, without a partner, someone else', async () => {
    await open()
    expect(otherParentLabels()).toEqual([
      'With Hanna Shevchuk · married',
      'With Liudmyla Sydorenko · married',
      'Without a partner',
      'Someone else…',
    ])
    await chooseOtherParent('With Hanna Shevchuk · married')
    await type('14 May 1921, abt. 1890', 'abt. 1958')
    const body = await saveIvan()
    expect(body).toMatchObject({
      relation: 'child',
      child_relation: 'birth',
      family_id: HANNA_FAMILY,
      person: { names: [{ type: 'birth', given: 'Ivan' }], birth: { date: { text: 'abt. 1958' } } },
    })
    expect(wrapper!.emitted('saved')?.[0]?.[0]).toMatchObject({ given: 'Ivan' })
  })

  it('shows what the server reads a typed date as, and the Living answer goes by it', async () => {
    const respond = mocks.fetcher.getMockImplementation()!
    let asked = 0
    let release = () => {}
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (path(input) !== '/dates/preview') return respond(input, init)
      const { text } = await new Request('https://x.test', init as RequestInit).json()
      asked += 1
      if (text !== 'бл. 1890') await new Promise<void>((resolve) => (release = resolve))
      return text === 'бл. 1890'
        ? Response.json({
            qualifier: 'about',
            calendar: 'gregorian',
            start: { year: 1890, month: null, day: null },
            end: null,
            display: 'abt. 1890',
            earliest: '1885-01-01',
            latest: '1895-12-31',
          })
        : Response.json(
            {
              detail: [
                {
                  type: 'value_error',
                  loc: ['body'],
                  msg: 'Value error, text: 03/04/1960 can mean 3 Apr or 4 Mar 1960: write the month as a word, 3 Apr 1960',
                },
              ],
            },
            { status: 422 },
          )
    })
    await open()
    const text = () => document.body.textContent!.replace(/\s+/g, ' ')
    expect(text()).toContain('Counts as living — no dates yet')
    await type('14 May 1921, abt. 1890', 'бл. 1890')
    await vi.waitFor(() => expect(text()).toContain('Reads as abt. 1890'))
    expect(text()).toContain('Deceased — born 1890, over 110 years ago')

    await type('14 May 1921, abt. 1890', '03/04/1960')
    await vi.waitFor(() => expect(asked).toBe(2))
    // Not answered yet: the Living line keeps its last answer.
    expect(text()).toContain('Deceased — born 1890, over 110 years ago')
    release()
    await vi.waitFor(() =>
      expect(text()).toContain(
        '03/04/1960 can mean 3 Apr or 4 Mar 1960: write the month as a word, 3 Apr 1960',
      ),
    )
    expect(text()).not.toContain('Reads as')
    expect(text()).not.toContain('Deceased — born')
  })

  it('asks for the other parent with one partner too, and starts on that partner', async () => {
    partnerFamilies = [family(HANNA_FAMILY, HANNA)]
    await open()
    expect(otherParentLabels()).toEqual([
      'With Hanna Shevchuk · married',
      'Without a partner',
      'Someone else…',
    ])
    expect(otherParent().props('modelValue')).toBe(HANNA_FAMILY)
    expect((await saveIvan()).family_id).toBe(HANNA_FAMILY)
  })

  it('starts on the latest ongoing partner', async () => {
    // Undated: the one added last.
    await open()
    expect(otherParent().props('modelValue')).toBe(OTHER_FAMILY)
    wrapper!.unmount()

    // An ended family is not the default while another is ongoing.
    partnerFamilies = [family(HANNA_FAMILY, HANNA), family(OTHER_FAMILY, LIUDMYLA, { ended: true })]
    await open()
    expect(otherParent().props('modelValue')).toBe(HANNA_FAMILY)
    wrapper!.unmount()

    // Dated: the latest marriage, whatever order they were added in.
    partnerFamilies = [
      family(HANNA_FAMILY, HANNA, { marriage: married(1971) }),
      family(OTHER_FAMILY, LIUDMYLA, { marriage: married(1950) }),
    ]
    await open()
    expect(otherParent().props('modelValue')).toBe(HANNA_FAMILY)
  })

  it('starts on Without a partner when there is no partner, and sends it', async () => {
    partnerFamilies = []
    await open()
    expect(otherParentLabels()).toEqual(['Without a partner', 'Someone else…'])
    expect(document.body.textContent).toContain('A new family of Mykola Kovalenko alone.')
    const body = await saveIvan()
    expect(body.without_partner).toBe(true)
    expect(body).not.toHaveProperty('family_id')
  })

  it('lists each partner-less family by its children, and a new family alone', async () => {
    const child = (given: string, relation: string) => ({
      person: summary(`${given}-id`, given, 'Kovalenko'),
      relation,
      other_relation: null,
      position: 0,
      citations: [],
    })
    const BIRTH_ALONE = '01a1556d-0000-7000-8000-00000000000d'
    const ADOPTED_ALONE = '01a1556d-0000-7000-8000-00000000000e'
    partnerFamilies = [
      family(HANNA_FAMILY, HANNA),
      family(BIRTH_ALONE, null, { children: [child('Marko', 'birth')] }),
      family(ADOPTED_ALONE, null, { children: [child('Yarema', 'adopted')] }),
    ]
    await open()
    expect(otherParentLabels()).toEqual([
      'With Hanna Shevchuk · married',
      'Without a partner · Marko',
      'Without a partner · Yarema (adopted)',
      'Without a partner, a new family',
      'Someone else…',
    ])
    await chooseOtherParent('Without a partner · Yarema (adopted)')
    expect((await saveIvan()).family_id).toBe(ADOPTED_ALONE)
    wrapper!.unmount()

    mocks.fetcher.mockClear()
    await open()
    await chooseOtherParent('Without a partner, a new family')
    expect(document.body.textContent).toContain('A new family of Mykola Kovalenko alone.')
    const body = await saveIvan()
    expect(body.without_partner).toBe(true)
    expect(body).not.toHaveProperty('family_id')
    wrapper!.unmount()

    // With no couple, a birth child's partner-less family is the default, never an adopted one's.
    partnerFamilies = [
      family(ADOPTED_ALONE, null, { children: [child('Yarema', 'adopted')] }),
      family(BIRTH_ALONE, null, { children: [child('Marko', 'birth')] }),
    ]
    await open()
    expect(otherParent().props('modelValue')).toBe(BIRTH_ALONE)
    wrapper!.unmount()
    // Two of them: which one is not for the form to guess.
    const SECOND_ALONE = '01a1556d-0000-7000-8000-00000000000f'
    partnerFamilies = [
      family(BIRTH_ALONE, null, { children: [child('Marko', 'birth')] }),
      family(SECOND_ALONE, null, { children: [child('Luka', 'birth')] }),
    ]
    await open()
    expect(otherParent().props('modelValue')).toBe('new-without-partner')
    wrapper!.unmount()
    partnerFamilies = [family(ADOPTED_ALONE, null, { children: [child('Yarema', 'adopted')] })]
    await open()
    expect(otherParentLabels()).toEqual([
      'Without a partner · Yarema (adopted)',
      'Without a partner, a new family',
      'Someone else…',
    ])
    expect(otherParent().props('modelValue')).toBe('new-without-partner')
  })

  it('keeps the field shut until the person’s families are in', async () => {
    let release: () => void = () => {}
    const fetcher = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (path(input) === `/people/${MYKOLA}` && (init?.method ?? 'GET') === 'GET')
        await new Promise<void>((resolve) => (release = resolve))
      return fetcher(input, init)
    })
    await open()
    expect(otherParent().props('disabled')).toBe(true)
    expect(otherParent().props('modelValue')).toBe(null)
    release()
    await flushPromises()
    expect(otherParent().props('disabled')).toBe(false)
    expect(otherParent().props('modelValue')).toBe(OTHER_FAMILY)
  })

  it('makes a new couple with someone else picked by a search, leaving out the partners', async () => {
    vi.useFakeTimers()
    const iryna = summary('01a1556d-0000-7000-8000-0000000000a3', 'Iryna', 'Hnatiuk')
    found = [HANNA, iryna, summary(MYKOLA, 'Mykola', 'Kovalenko')]
    await open()
    await chooseOtherParent('Someone else…')

    // Nobody picked yet: the field says so and nothing is sent.
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()
    expect(sent()).toEqual([])
    expect(document.body.textContent).toContain('Choose the other parent')

    await type('Search the other parent by name', 'a')
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    const rows = [
      ...document.body.querySelectorAll('.fam-person-search__results .fam-row-title'),
    ].map((row) => row.textContent)
    expect(rows).toEqual(['Iryna Hnatiuk'])
    ;(
      document.body.querySelector(
        '.fam-person-search__results [role="button"], .fam-person-search__results button',
      ) as HTMLElement
    ).click()
    await flushPromises()
    expect(document.body.textContent).toContain(
      'A new couple: Mykola Kovalenko and Iryna Hnatiuk, with the child.',
    )
    button('Save').click()
    await flushPromises()
    const [request] = sent()
    const body = await request!.json()
    expect(body).toMatchObject({ relation: 'child', other_parent_id: iryna.id })
    expect(body).not.toHaveProperty('family_id')
  })

  it('puts a pair that already has a family on the Other parent field', async () => {
    const existing = '01a1556d-0000-7000-8000-00000000000c'
    relativeReply = () =>
      Response.json(
        {
          detail: {
            code: 'family.duplicate_pair',
            message: 'server words',
            params: { family_id: existing, path: 'other_parent_id' },
          },
        },
        { status: 409 },
      )
    await open()
    await saveIvan()
    const field = [...document.body.querySelectorAll('fieldset')].find((item) =>
      item.textContent?.includes('Other parent'),
    )
    expect(field?.textContent).toContain('These two are already partners in another family.')
    button('Open the existing family').click()
    expect(wrapper!.emitted('openFamily')).toEqual([[existing]])
  })

  it('asks no other parent for a parent, a partner or a sibling', async () => {
    for (const relation of ['parent', 'partner', 'sibling'] as const) {
      await open(relation)
      expect(otherParent().exists()).toBe(false)
      wrapper!.unmount()
    }
    wrapper = null
  })

  describe('name chips', () => {
    const hint = (value: string, sex: string | null, source = 'father') => ({ value, sex, source })
    /** Each chip row as "value / value · source". */
    const chips = () =>
      [...document.body.querySelectorAll('.fam-chips')].map(
        (row) =>
          `${[...row.querySelectorAll('button')].map((b) => b.textContent?.trim()).join(' / ')} ${row.querySelector('.fam-chips__source')?.textContent?.trim()}`,
      )
    const input = (placeholder: string) =>
      document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)!

    it('names each chip by its field, value and source, not by the value alone', async () => {
      nameHints = {
        given: [],
        patronymic: [hint('Миколайович', 'male'), hint('Миколаївна', 'female')],
        surname: [hint('Коваленко', 'male')],
      }
      await open()
      const names = [...document.body.querySelectorAll('.fam-chips button')].map((b) => [
        b.textContent?.trim(),
        b.getAttribute('aria-label'),
      ])
      expect(names).toEqual([
        ['Миколайович', 'Patronymic: Миколайович (from father)'],
        ['Миколаївна', 'Patronymic: Миколаївна (from father)'],
        ['Коваленко', 'Birth surname: Коваленко (from father)'],
      ])
    })

    it('offers a child’s patronymic and surname from the father, filling nothing until a tap', async () => {
      nameHints = {
        given: [],
        patronymic: [hint('Миколайович', 'male'), hint('Миколаївна', 'female')],
        surname: [hint('Коваленко', 'male'), hint('Коваленко', 'female')],
      }
      await open()
      expect(hintQueries.at(-1)).toEqual({ relation: 'child', family_id: OTHER_FAMILY })
      expect(input('e.g. Petrovych').value).toBe('')
      expect(input('e.g. Kovalenko').value).toBe('')
      // No sex yet: both forms; the same surname once.
      expect(chips()).toEqual(['Миколайович / Миколаївна · from father', 'Коваленко · from father'])

      button('Female').click()
      await flushPromises()
      expect(chips()).toEqual(['Миколаївна · from father', 'Коваленко · from father'])
      button('Миколаївна').click()
      await flushPromises()
      expect(input('e.g. Petrovych').value).toBe('Миколаївна')
      expect(chips()).toEqual(['Коваленко · from father'])

      await chooseOtherParent('With Hanna Shevchuk · married')
      expect(hintQueries.at(-1)).toEqual({ relation: 'child', family_id: HANNA_FAMILY })
      await chooseOtherParent('Without a partner')
      expect(hintQueries.at(-1)).toEqual({ relation: 'child' })

      await type('e.g. Mykola', 'Ганна')
      button('Save').click()
      await flushPromises()
      const body = await sent()[0]!.json()
      expect(body.person.names[0]).toMatchObject({
        given: 'Ганна',
        patronymic: 'Миколаївна',
        surname: null,
      })
    })

    it('asks with the other parent picked under Someone else', async () => {
      vi.useFakeTimers()
      const iryna = summary('01a1556d-0000-7000-8000-0000000000a3', 'Iryna', 'Hnatiuk')
      found = [iryna]
      await open()
      await chooseOtherParent('Someone else…')
      expect(hintQueries.at(-1)).toEqual({ relation: 'child' })
      await type('Search the other parent by name', 'I')
      await vi.advanceTimersByTimeAsync(250)
      await flushPromises()
      ;(
        document.body.querySelector(
          '.fam-person-search__results [role="button"], .fam-person-search__results button',
        ) as HTMLElement
      ).click()
      await flushPromises()
      expect(hintQueries.at(-1)).toEqual({ relation: 'child', other_parent_id: iryna.id })
    })

    it('offers a father’s name from the child, and nothing for a mother', async () => {
      nameHints = {
        given: [hint('Олександр', 'male', 'child')],
        patronymic: [],
        surname: [hint('Мельник', 'male', 'child')],
      }
      await open('parent')
      expect(hintQueries.at(-1)).toEqual({ relation: 'parent' })
      // No sex chosen yet for a parent: a mother's birth surname is never guessed.
      expect(chips()).toEqual([])
      button('Male').click()
      await flushPromises()
      expect(chips()).toEqual(['Олександр · from child’s patronymic', 'Мельник · from child'])
      button('Female').click()
      await flushPromises()
      expect(chips()).toEqual([])
    })

    describe('Sex from a patronymic chip', () => {
      const fatherHints = () => ({
        given: [],
        patronymic: [
          hint('Миколайович', 'male'),
          hint('Миколаївна', 'female'),
          hint('Бойко', null),
        ],
        surname: [],
      })
      const shownSex = () =>
        document.body
          .querySelector('[role="radiogroup"][aria-label="Sex"] [aria-checked="true"]')
          ?.textContent?.trim()
      const note = () =>
        [...document.body.querySelectorAll('.fam-add__empty')]
          .map((p) => p.textContent?.trim())
          .find((text) => text?.includes('from the patronymic')) ?? ''
      async function pick(label: string) {
        button(label).click()
        await flushPromises()
      }

      it('sets an Unknown Sex to the chip’s sex, says why, follows the other variant and saves it', async () => {
        nameHints = fatherHints()
        await open()
        expect(shownSex()).toBe('Unknown')

        await pick('Миколаївна')
        expect(shownSex()).toBe('Female')
        expect(note()).toBe('Female · from the patronymic Миколаївна.')

        // The other variant stays on offer and takes Sex with it.
        expect(chips()[0]).toBe('Миколайович / Бойко · from father')
        await pick('Миколайович')
        expect(input('e.g. Petrovych').value).toBe('Миколайович')
        expect(shownSex()).toBe('Male')
        expect(note()).toBe('Male · from the patronymic Миколайович.')

        const body = await saveIvan()
        expect(body.person.sex).toBe('male')
        expect(body.person.names[0].patronymic).toBe('Миколайович')
      })

      it('puts Sex back to Unknown when that patronymic is cleared or typed over', async () => {
        nameHints = fatherHints()
        await open()
        await pick('Миколаївна')
        await type('e.g. Petrovych', 'Миколаївн')
        expect(shownSex()).toBe('Unknown')
        expect(note()).toBe('')

        await pick('Миколаївна')
        expect(shownSex()).toBe('Female')
        await type('e.g. Petrovych', '')
        expect(shownSex()).toBe('Unknown')
        expect(note()).toBe('')
      })

      it('never changes a Sex the user chose, even Unknown or the chip’s own', async () => {
        nameHints = fatherHints()
        await open()
        await pick('Unknown')
        await pick('Миколаївна')
        expect(shownSex()).toBe('Unknown')
        expect(note()).toBe('')

        // Chosen after a chip set it: no chip moves it again.
        await pick('Миколайович')
        expect(shownSex()).toBe('Unknown')
        await type('e.g. Petrovych', '')
        await pick('Female')
        await pick('Миколаївна')
        await type('e.g. Petrovych', '')
        expect(shownSex()).toBe('Female')

        const body = await saveIvan()
        expect(body.person.sex).toBe('female')
      })

      it('keeps Sex for a chip without a sex and for a patronymic typed by hand', async () => {
        nameHints = fatherHints()
        await open()
        await pick('Бойко')
        expect(input('e.g. Petrovych').value).toBe('Бойко')
        expect(shownSex()).toBe('Unknown')
        await type('e.g. Petrovych', 'Миколаївна')
        expect(shownSex()).toBe('Unknown')
        expect(note()).toBe('')

        const body = await saveIvan()
        expect(body.person.sex).toBe('unknown')
      })

      it('leaves Sex to the user once they change it after a chip set it', async () => {
        nameHints = fatherHints()
        await open()
        await pick('Миколаївна')
        await pick('Male')
        expect(note()).toBe('')
        await type('e.g. Petrovych', '')
        expect(shownSex()).toBe('Male')
      })
    })

    it('asks nothing for a partner', async () => {
      await open('partner')
      expect(hintQueries).toEqual([])
    })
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

  it('says, once saved, that the new partner is the person’s own ancestor', async () => {
    const message = 'Mykola Kovalenko is Ivan Kovalenko’s great-grandfather'
    relativeReply = () =>
      Response.json(
        {
          person: summary('01a1556d-0000-7000-8000-0000000000c1', 'Ivan', 'Kovalenko'),
          family: {
            warnings: [
              {
                code: 'family.partner_is_relative',
                message,
                ancestor_id: MYKOLA,
                descendant_id: 'x',
              },
            ],
          },
        },
        { status: 201 },
      )
    await open('partner')
    await type('e.g. Mykola', 'Ivan')
    button('Save').click()
    await flushPromises()
    expect(wrapper!.emitted('saved')).toHaveLength(1)
    // The sheet stays, with the form gone, to say so; Close shuts it.
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    expect(document.body.textContent).toContain(`Saved all the same: ${message}.`)
    expect(() => button('Save')).toThrow()
    button('Close').click()
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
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
          family: { warnings: [] },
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
          family: { warnings: [] },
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

    expect(
      document.querySelector<HTMLButtonElement>('dialog[open] button[aria-label="Close"]')
        ?.disabled,
    ).toBe(true)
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
          family: { warnings: [] },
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
    button('Spouse').click()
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
