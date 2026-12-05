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
import type { Person } from '../../src/api/contracts'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import {
  citationOut,
  control,
  S1,
  S1_ID,
  S4_ID,
  settle,
  sourcePage,
  summaryOf,
  S4,
  typeInto,
} from '../support/citations'
import { pressOutside } from '../support/modal'

const HANNA = '01a1556d-0000-7000-8000-0000000000a1'
const MARRIED = '01a1556d-0000-7000-8000-0000000000b1'
const BIRTH = '01a1556d-0000-7000-8000-0000000000b2'

const name = (
  id: string,
  type: string,
  given: string,
  surname: string | null,
  position: number,
) => ({
  id,
  position,
  type,
  given,
  patronymic: null,
  surname,
  prefix: null,
  suffix: null,
  nickname: null,
  note: null,
  script: 'latin',
  display: [given, surname].filter(Boolean).join(' '),
})

function hanna(fields: Partial<Person> = {}): Person {
  return {
    id: HANNA,
    display_name: 'Hanna Kovalenko',
    given: 'Hanna',
    patronymic: null,
    surname: 'Kovalenko',
    birth_surname: 'Shevchuk',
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
    names: [
      name(MARRIED, 'married', 'Hanna', 'Kovalenko', 0),
      name(BIRTH, 'birth', 'Hanna', 'Shevchuk', 1),
    ],
    living_override: null,
    biography: null,
    events: [],
    relatives: { step_parents: [], parents: [], families: [], siblings: [] },
    living_derived: {
      living: false,
      reason: 'death_recorded',
      year: 2009,
      relative: null,
      relation: null,
      generations: null,
    },
    oldest_line: null,
    ...fields,
  } as Person
}

let patchReply: () => Response | Promise<Response>

function patches(): Request[] {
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
    .filter((request) => request.method === 'PATCH')
}

function button(label: string, root: ParentNode = document.body): HTMLButtonElement {
  const found = [...root.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function row(label: string): HTMLElement {
  const found = document.body.querySelector<HTMLElement>(`section[aria-label="${label}"]`)
  if (!found) throw new Error(`no ${label} row`)
  return found
}

async function type(root: ParentNode, placeholder: string, value: string) {
  const input = root.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
  if (!input) throw new Error(`no ${placeholder} field`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

const saved = () => Response.json(hanna())

describe('Edit a person', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    patchReply = saved
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (init?.method === 'PATCH') return patchReply()
      if (String(input).includes('/sources')) return sourcePage([summaryOf(S4)])
      return Response.json({})
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open(person = hanna()) {
    wrapper = mount(EditPersonDrawer, {
      attachTo: document.body,
      props: { show: false, person },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  async function pending() {
    let answer: (response: Response) => void = () => {}
    patchReply = () => new Promise<Response>((resolve) => (answer = resolve))
    return (response: Response) => answer(response)
  }

  it('sends the reordered names with their ids and nothing that did not change', async () => {
    await open()
    button('Move name 2 up').click()
    await flushPromises()
    button('Add name').click()
    await flushPromises()
    await type(row('Name 3'), 'e.g. Hanna', 'Ганна')
    button('Save').click()
    await flushPromises()

    const [request, ...more] = patches()
    expect(more).toEqual([])
    expect(new URL(request!.url).pathname).toBe(`/api/people/${HANNA}`)
    const body = await request!.json()
    expect(Object.keys(body)).toEqual(['names'])
    expect(body.names.map((item: { id?: string }) => item.id ?? null)).toEqual([
      BIRTH,
      MARRIED,
      null,
    ])
    expect(body.names[0]).toMatchObject({ type: 'birth', given: 'Hanna', surname: 'Shevchuk' })
    expect(body.names[2]).not.toHaveProperty('id')
    expect(body.names[2]).toMatchObject({ given: 'Ганна', surname: null })
    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(wrapper!.emitted('update:show')?.at(-1)).toEqual([false])
  })

  it('puts a research suggestion in the shown name’s empty field, saved only with Save', async () => {
    const field = (placeholder: string) =>
      row('Display name').querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)!
    wrapper = mount(EditPersonDrawer, {
      attachTo: document.body,
      props: {
        show: false,
        person: hanna(),
        prefill: { patronymic: 'Тарасівна', surname: 'Мельник' },
      },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
    expect(field('e.g. Ivanivna').value).toBe('Тарасівна')
    // A surname already there stays.
    expect(field('e.g. Shevchuk').value).toBe('Kovalenko')
    expect(patches()).toEqual([])

    button('Save').click()
    await flushPromises()
    const [request] = patches()
    const body = await request!.json()
    expect(body.names[0]).toMatchObject({
      id: MARRIED,
      patronymic: 'Тарасівна',
      surname: 'Kovalenko',
    })
  })

  const removeButton = (label: string) =>
    [...document.body.querySelectorAll('button')].find(
      (b) => b.getAttribute('aria-label') === label,
    ) ?? null

  it('folds a removed name to one line with Undo, and Undo brings it back as it was', async () => {
    await open()
    button('Remove name 2').click()
    await flushPromises()
    const folded = row('Hanna Shevchuk')
    expect(folded.textContent).toContain('will be removed')
    expect(folded.querySelector('input')).toBeNull()

    button('Undo', folded).click()
    await flushPromises()
    expect(row('Name 2').textContent).not.toContain('will be removed')
    expect(
      row('Name 2').querySelector<HTMLInputElement>('input[placeholder="e.g. Shevchuk"]')!.value,
    ).toBe('Shevchuk')
    // Back as it was: nothing to save.
    button('Save').click()
    await flushPromises()
    expect(patches()).toEqual([])
  })

  it('saves without a folded name, even one with an unfinished field', async () => {
    await open()
    button('Add name').click()
    await flushPromises()
    // Left empty, the new name would stop Save with «A given name or a surname».
    button('Remove name 3').click()
    button('Remove name 1').click()
    await flushPromises()
    button('Save').click()
    await flushPromises()

    const [request, ...more] = patches()
    expect(more).toEqual([])
    const body = await request!.json()
    expect(body.names).toEqual([expect.objectContaining({ id: BIRTH, surname: 'Shevchuk' })])
  })

  it('counts a removed name as a change: closing asks, and Save sends the rest', async () => {
    await open()
    button('Remove name 1').click()
    await flushPromises()
    pressOutside()
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    expect(
      document.querySelector('dialog.ik-confirm[open] .ik-confirm__title')?.textContent?.trim(),
    ).toBe('Discard changes?')
    button('Keep editing').click()
    await flushPromises()
    button('Save').click()
    await flushPromises()

    const body = await patches()[0]!.json()
    expect(Object.keys(body)).toEqual(['names'])
    expect(body.names).toEqual([expect.objectContaining({ id: BIRTH, surname: 'Shevchuk' })])
  })

  it('makes the next name the display name when the first is folded, and moves past folded ones', async () => {
    const surname = (label: string) =>
      row(label).querySelector<HTMLInputElement>('input[placeholder="e.g. Shevchuk"]')!.value
    await open()
    button('Add name').click()
    await flushPromises()
    await type(row('Name 3'), 'e.g. Shevchuk', 'Melnyk')
    button('Remove name 1').click()
    await flushPromises()
    // Save sends Shevchuk first: it is the display name now, and nothing goes above it.
    expect(surname('Display name')).toBe('Shevchuk')
    expect(surname('Name 2')).toBe('Melnyk')
    expect(button('Move name 1 up').disabled).toBe(true)
    expect(row('Hanna Kovalenko').textContent).toContain('will be removed')

    // A folded name between two kept ones is no stop for ↑.
    button('Undo', row('Hanna Kovalenko')).click()
    await flushPromises()
    button('Remove name 2').click()
    await flushPromises()
    button('Move name 2 up').click()
    await flushPromises()
    expect(surname('Display name')).toBe('Melnyk')
    expect(surname('Name 2')).toBe('Kovalenko')
    // The last kept name goes no lower: only a folded one follows it.
    expect(button('Move name 2 down').disabled).toBe(true)
  })

  it('keeps at least one name: the only one left has no ×', async () => {
    await open()
    expect(removeButton('Remove name 1')).not.toBeNull()
    button('Remove name 2').click()
    await flushPromises()
    expect(row('Hanna Shevchuk').textContent).toContain('will be removed')
    expect(removeButton('Remove name 1')).toBeNull()
    expect(row('Display name').textContent).not.toContain('will be removed')
  })

  it('moves a name down with its ↓ and up with its ↑', async () => {
    await open()
    const surnames = () =>
      [
        ...document.body.querySelectorAll<HTMLInputElement>('input[placeholder="e.g. Shevchuk"]'),
      ].map((input) => input.value)
    button('Move name 1 down').click()
    await flushPromises()
    expect(surnames()).toEqual(['Shevchuk', 'Kovalenko'])
    button('Move name 2 up').click()
    await flushPromises()
    expect(surnames()).toEqual(['Kovalenko', 'Shevchuk'])
  })

  it('sends null for Auto and says what the records say', async () => {
    await open(hanna({ living_override: true, living: true }))
    expect(document.body.textContent).toContain(
      'Set by hand; the records say: deceased — death recorded, 2009',
    )
    button('Auto').click()
    await flushPromises()
    expect(document.body.textContent).toContain('Deceased — death recorded, 2009')
    button('Save').click()
    await flushPromises()

    const body = await patches()[0]!.json()
    expect(body).toEqual({ living_override: null })
  })

  it('shows a 422 on the name row and field it names', async () => {
    patchReply = () =>
      Response.json(
        {
          detail: [
            {
              loc: ['body', 'names', 1, 'given'],
              msg: 'String should have at most 200 characters',
            },
          ],
        },
        { status: 422 },
      )
    await open()
    await type(row('Name 2'), 'e.g. Hanna', 'H'.repeat(201))
    button('Save').click()
    await flushPromises()

    expect(row('Name 2').textContent).toContain('String should have at most 200 characters')
    expect(row('Display name').textContent).not.toContain('at most 200')
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })

  it('shows a 422 on names.0.given on the display name row', async () => {
    patchReply = () =>
      Response.json(
        { detail: [{ loc: ['body', 'names', 0, 'given'], msg: 'Value error, Too long' }] },
        { status: 422 },
      )
    await open()
    await type(row('Display name'), 'e.g. Hanna', 'Hanna Maria')
    button('Save').click()
    await flushPromises()

    expect(row('Display name').textContent).toContain('Too long')
    expect(row('Name 2').textContent).not.toContain('Too long')
  })

  it('shows the app’s own 422 for a name on that row', async () => {
    patchReply = () =>
      Response.json(
        {
          detail: {
            code: 'name_not_found',
            message: 'No such name of this person',
            params: { path: 'names[1].id' },
          },
        },
        { status: 422 },
      )
    await open()
    await type(row('Name 2'), 'e.g. Hanna', 'Ганна')
    button('Save').click()
    await flushPromises()

    expect(row('Name 2').textContent).toContain('No such name of this person')
    expect(row('Display name').textContent).not.toContain('No such name')
  })

  it('sends one request when the form is submitted twice while saving', async () => {
    const answer = await pending()
    await open()
    await type(row('Display name'), 'e.g. Hanna', 'Hanusia')
    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    button('Save').click()
    await flushPromises()
    answer(saved())
    await flushPromises()

    expect(patches()).toHaveLength(1)
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('cannot be dismissed while saving', async () => {
    const answer = await pending()
    await open()
    await type(row('Display name'), 'e.g. Hanna', 'Hanusia')
    button('Save').click()
    await flushPromises()

    expect(
      document.querySelector<HTMLButtonElement>('dialog[open] button[aria-label="Close"]')
        ?.disabled,
    ).toBe(true)
    expect(button('Cancel').disabled).toBe(true)
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
    )
    pressOutside()
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    answer(saved())
    await flushPromises()
  })

  it('leaves a sheet reopened during a save alone when the earlier answer lands', async () => {
    const answer = await pending()
    await open()
    await type(row('Display name'), 'e.g. Hanna', 'Hanusia')
    button('Save').click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    await type(row('Display name'), 'e.g. Hanna', 'Anna')
    answer(saved())
    await flushPromises()

    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    expect(
      row('Display name').querySelector<HTMLInputElement>('input[placeholder="e.g. Hanna"]')?.value,
    ).toBe('Anna')
  })

  it('keeps an earlier save’s 422 off a reopened sheet', async () => {
    const answer = await pending()
    await open()
    await type(row('Display name'), 'e.g. Hanna', 'Hanusia')
    button('Save').click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    answer(
      Response.json(
        { detail: [{ loc: ['body', 'biography'], msg: 'Value error, Too long' }] },
        { status: 422 },
      ),
    )
    await flushPromises()

    expect(document.body.textContent).not.toContain('Too long')
  })

  describe('sources for a name', () => {
    const CITED = '01a1556d-0000-7000-8000-0000000c0001'
    const cited = () =>
      hanna({
        names: [
          name(MARRIED, 'married', 'Hanna', 'Kovalenko', 0),
          {
            ...name(BIRTH, 'birth', 'Hanna', 'Shevchuk', 1),
            citations: [citationOut(CITED, S1, { page: 'ark. 45', quality: 'primary' })],
          },
        ] as Person['names'],
      })

    async function citeS4(root: HTMLElement) {
      button('Cite a source for this name', root).click()
      await flushPromises()
      await typeInto('Search sources', 'letter', root)
      await settle()
      root.querySelector<HTMLButtonElement>('.fam-cite-pick__results button')!.click()
      await flushPromises()
    }

    it('keeps them folded, with their count', async () => {
      await open(cited())
      expect(button('Sources for this name · 1', row('Name 2')).getAttribute('aria-expanded')).toBe(
        'false',
      )
      expect(button('Sources for this name', row('Display name'))).toBeTruthy()
      expect(row('Name 2').querySelector('.fam-cites')).toBeNull()
    })

    it('sends a name’s citations only for the name whose list changed', async () => {
      await open(cited())
      button('Sources for this name · 1', row('Name 2')).click()
      await flushPromises()
      button(`Edit the citation of S1 ${S1.title}`, row('Name 2')).click()
      await flushPromises()
      await typeInto('Page', 'ark. 46', row('Name 2'))
      button('Save').click()
      await flushPromises()

      const body = await patches()[0]!.json()
      expect(Object.keys(body)).toEqual(['names'])
      expect(body.names[0]).not.toHaveProperty('citations')
      expect(body.names[1].citations).toEqual([
        {
          id: CITED,
          source_id: S1_ID,
          page: 'ark. 46',
          quality: 'primary',
          excerpt: null,
          note: null,
        },
      ])
    })

    it('sends a new name’s citations when it has some', async () => {
      await open()
      button('Add name').click()
      await flushPromises()
      await type(row('Name 3'), 'e.g. Hanna', 'Ганна')
      button('Add name').click()
      await flushPromises()
      await type(row('Name 4'), 'e.g. Hanna', 'Анна')
      button('Sources for this name', row('Name 3')).click()
      await flushPromises()
      await citeS4(row('Name 3'))
      button('Save').click()
      await flushPromises()

      const body = await patches()[0]!.json()
      expect(body.names[2].citations).toEqual([
        { source_id: S4_ID, page: null, quality: null, excerpt: null, note: null },
      ])
      expect(body.names[3]).not.toHaveProperty('citations')
      expect(body.names[0]).not.toHaveProperty('citations')
    })

    it('shows a 422 on a new source’s title in that name’s sources', async () => {
      patchReply = () =>
        Response.json(
          {
            detail: {
              code: 'validation',
              message: 'Title is too long',
              params: { path: 'names[1].citations[0].source.title' },
            },
          },
          { status: 422 },
        )
      await open()
      button('Sources for this name', row('Name 2')).click()
      await flushPromises()
      button('Cite a source for this name', row('Name 2')).click()
      await flushPromises()
      button('New source', row('Name 2')).click()
      await flushPromises()
      await typeInto('Source title', 'Metric book', row('Name 2'))
      button('Save').click()
      await flushPromises()

      const field = control('Source title', row('Name 2')).closest('.ik-field')!
      expect(field.textContent).toContain('Title is too long')
      expect(document.body.textContent).not.toContain('The changes could not be saved')
    })
  })
})
