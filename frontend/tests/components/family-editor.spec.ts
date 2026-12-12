import { flushPromises, mount } from '@vue/test-utils'
import { SelectChip } from '@inator3000/ui-kit/v2'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, success: vi.fn(), warning: vi.fn() }
})
vi.mock('@inator3000/ui-kit/v2', async (original) => ({
  ...(await original<typeof import('@inator3000/ui-kit/v2')>()),
  useToast: () => ({ success: mocks.success, error: vi.fn(), warning: mocks.warning }),
}))

import { setTokensFromResponse } from '../../src/api/client'
import FamilyEditorDrawer from '../../src/components/FamilyEditorDrawer.vue'
import {
  buttonNamed,
  citationOut,
  control,
  S1,
  S4,
  S4_ID,
  settle,
  sourcePage,
  summaryOf,
  typeInto,
} from '../support/citations'
import { pressOutside } from '../support/modal'

const FAMILY = '01a1556d-0000-7000-8000-0000000000f1'
const OTHER = '01a1556d-0000-7000-8000-0000000000f2'
const PETRO = '01a1556d-0000-7000-8000-0000000000a1'
const LIUDMYLA = '01a1556d-0000-7000-8000-0000000000a2'
const IRYNA = '01a1556d-0000-7000-8000-0000000000c1'
const ANDRII = '01a1556d-0000-7000-8000-0000000000c2'
const NATALIA = '01a1556d-0000-7000-8000-0000000000a3'

const summary = (id: string, given: string, surname: string, sex = 'female') => ({
  id,
  display_name: `${given} ${surname}`,
  given,
  surname,
  birth_surname: surname,
  patronymic: null,
  other_names: [],
  sex,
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
const member = (
  person: ReturnType<typeof summary>,
  position: number,
  relation2 = 'birth',
  citations: unknown[] = [],
) => ({
  person,
  relation1: 'birth',
  relation2,
  position,
  citations,
})
const event = (label: string, display: string) => ({
  id: `${label}-id`,
  type: label.toLowerCase(),
  custom_type: null,
  label,
  date: { display },
  place_text: null,
  description: null,
  note: null,
  participants: [],
  created_at: '2026-10-19T00:00:00Z',
  updated_at: '2026-10-19T00:00:00Z',
})
function familyOut(overrides: Record<string, unknown> = {}) {
  return {
    id: FAMILY,
    partner1: summary(PETRO, 'Petro', 'Kovalenko', 'male'),
    partner2: summary(LIUDMYLA, 'Liudmyla', 'Sydorenko'),
    kind: 'married',
    note: null,
    children: [
      member(summary(IRYNA, 'Iryna', 'Kovalenko'), 0, 'adopted'),
      member(summary(ANDRII, 'Andrii', 'Kovalenko', 'male'), 1),
    ],
    marriage: { event_id: 'm', date: { display: '12 Oct 1947' }, place_text: null },
    divorce: null,
    ended: false,
    events: [event('Marriage', '12 Oct 1947'), event('Divorce', '1980')],
    warnings: [],
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
    ...overrides,
  }
}
const otherFamily = (overrides: Record<string, unknown> = {}) =>
  familyOut({
    id: OTHER,
    partner2: summary(NATALIA, 'Natalia', 'Petrenko'),
    children: [],
    events: [],
    marriage: null,
    ...overrides,
  })

type Reply = (request: Request) => Response | Promise<Response>
let replies: Record<string, Reply>

function sent(method?: string): Request[] {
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
    .filter((request) => !method || request.method === method)
}
const route = (request: Request) =>
  `${request.method} ${new URL(request.url).pathname.replace(/^\/api/, '')}`

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}
const text = () => document.body.textContent ?? ''
const refusal = (status: number, code: string, params: Record<string, string> = {}) =>
  Response.json({ detail: { code, message: 'server words', params } }, { status })
function held() {
  let answer: (response: Response) => void = () => {}
  const reply: Reply = () => new Promise<Response>((resolve) => (answer = resolve))
  return { reply, answer: (response: Response) => answer(response) }
}

describe('Edit a family', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    replies = {
      [`GET /families/${FAMILY}`]: () => Response.json(familyOut()),
      [`GET /families/${OTHER}`]: () => Response.json(otherFamily()),
    }
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request = new Request(
        new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
        init,
      )
      const key = route(request)
      const reply = replies[key] ?? (key.startsWith('GET /people') ? replies['GET /people'] : null)
      return reply ? reply(request) : Response.json(familyOut())
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
  })

  /** With real transitions: a popup acts once it has opened (after-enter). */
  async function openLive() {
    wrapper = mount(FamilyEditorDrawer, {
      attachTo: document.body,
      props: { show: false, familyId: FAMILY },
      global: { stubs: { transition: false } },
    })
    await wrapper.setProps({ show: true })
    await opened()
  }
  async function opened() {
    await new Promise((resolve) => setTimeout(resolve, 400))
    await flushPromises()
  }
  const focusedPopup = () => document.activeElement?.closest('dialog[open]')?.textContent ?? ''

  async function open(familyId = FAMILY) {
    wrapper = mount(FamilyEditorDrawer, {
      attachTo: document.body,
      props: { show: false, familyId },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  it('shows partners, children in order and each child’s relation to each partner', async () => {
    await open()
    expect(text()).toContain('Petro Kovalenko')
    expect(text()).toContain('Liudmyla Sydorenko')
    expect(text().indexOf('Iryna Kovalenko')).toBeLessThan(text().indexOf('Andrii Kovalenko'))
    const chips = wrapper!.findAllComponents(SelectChip)
    expect(chips.map((chip) => chip.props('ariaLabel'))).toEqual([
      'Iryna Kovalenko to Petro Kovalenko',
      'Iryna Kovalenko to Liudmyla Sydorenko',
      'Andrii Kovalenko to Petro Kovalenko',
      'Andrii Kovalenko to Liudmyla Sydorenko',
    ])
    expect(chips.map((chip) => chip.props('modelValue'))).toEqual([
      'birth',
      'adopted',
      'birth',
      'birth',
    ])
  })

  it('sends one change at a time: a second control while one is saving sends nothing', async () => {
    const save = held()
    replies[`PATCH /families/${FAMILY}/children/${ANDRII}`] = save.reply
    await open()
    button('Move Andrii Kovalenko up').click()
    button('Move Iryna Kovalenko down').click()
    button('Partners').click()
    await flushPromises()
    save.answer(Response.json(familyOut()))
    await flushPromises()

    const changes = sent().filter((request) => request.method !== 'GET')
    expect(changes.map(route)).toEqual([`PATCH /families/${FAMILY}/children/${ANDRII}`])
    expect(await changes[0]!.json()).toEqual({ position: 0 })
    expect(wrapper!.emitted('changed')).toEqual([[{ familyId: FAMILY, deleted: false }]])
  })

  it('changes the relationship kind and a child’s relation to one partner', async () => {
    await open()
    button('Partners').click()
    await flushPromises()
    wrapper!.findAllComponents(SelectChip)[3]!.vm.$emit('update:modelValue', 'foster')
    await flushPromises()

    const changes = sent().filter((request) => request.method === 'PATCH')
    expect(changes.map(route)).toEqual([
      `PATCH /families/${FAMILY}`,
      `PATCH /families/${FAMILY}/children/${ANDRII}`,
    ])
    expect(await changes[0]!.json()).toEqual({ kind: 'partners' })
    expect(await changes[1]!.json()).toEqual({ relation2: 'foster' })
  })

  it('says an Unknown couple with a Marriage event shows as married, and sets Married on request', async () => {
    replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut({ kind: 'unknown' }))
    await open()
    expect(text()).toContain('Shown as married: there is a Marriage event')
    // Nothing is saved until the button is pressed.
    expect(sent('PATCH')).toEqual([])

    replies[`PATCH /families/${FAMILY}`] = () => Response.json(familyOut({ kind: 'married' }))
    button('Set to Married').click()
    await flushPromises()

    const changes = sent('PATCH')
    expect(changes.map(route)).toEqual([`PATCH /families/${FAMILY}`])
    expect(await changes[0]!.json()).toEqual({ kind: 'married' })
    expect(text()).not.toContain('Shown as married')
  })

  it('gives no married hint to an Unknown couple without a Marriage event', async () => {
    replies[`GET /families/${FAMILY}`] = () =>
      Response.json(
        familyOut({ kind: 'unknown', events: [event('Divorce', '1980')], marriage: null }),
      )
    await open()
    expect(text()).not.toContain('Shown as married')
    expect(() => button('Set to Married')).toThrow()
  })

  it('moves the focus into the popup once the family is loaded', async () => {
    await openLive()
    expect(focusedPopup()).toContain('Petro Kovalenko')
  })

  it('gives the delete confirmation the focus, and Esc closes only it', async () => {
    await openLive()
    button('Delete family').click()
    await opened()
    expect(focusedPopup()).toContain('stay in the archive')

    const confirmation = [...document.querySelectorAll<HTMLDialogElement>('dialog[open]')].at(-1)!
    confirmation.dispatchEvent(new Event('cancel', { cancelable: true }))
    await opened()
    expect(confirmation.open).toBe(false)
    expect(text()).toContain('Petro Kovalenko')
    expect(sent('DELETE')).toEqual([])
  })

  it('opens a child’s relation menu inside the popup and takes the option clicked there', async () => {
    await open()
    const chip = button('Andrii Kovalenko to Liudmyla Sydorenko: Birth')
    chip.click()
    await flushPromises()
    const options = [...chip.parentElement!.querySelectorAll<HTMLElement>('[role=option]')]
    // A step-parent is a partner of the child's parent, never a link: no Step here.
    expect(options.map((option) => option.textContent?.trim())).toEqual([
      'Birth',
      'Adopted',
      'Foster',
      'Unknown',
    ])
    const foster = options.find((option) => option.textContent?.trim() === 'Foster')
    foster!.click()
    await flushPromises()

    const changes = sent().filter((request) => request.method === 'PATCH')
    expect(changes.map(route)).toEqual([`PATCH /families/${FAMILY}/children/${ANDRII}`])
    expect(await changes[0]!.json()).toEqual({ relation2: 'foster' })
  })

  it('cannot be dismissed while a change is saving', async () => {
    const save = held()
    replies[`PATCH /families/${FAMILY}`] = save.reply
    await open()
    button('Remove Liudmyla Sydorenko from the family').click()
    await flushPromises()

    expect(
      document.querySelector<HTMLButtonElement>('dialog[open] button[aria-label="Close"]')
        ?.disabled,
    ).toBe(true)
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
    )
    pressOutside()
    expect(button('Done').disabled).toBe(true)
    await flushPromises()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
    save.answer(Response.json(familyOut({ partner2: null })))
    await flushPromises()
    expect(await sent('PATCH')[0]!.json()).toEqual({ partner2_id: null })
  })

  it('ignores an earlier family’s answer after switching to another family', async () => {
    const save = held()
    replies[`PATCH /families/${FAMILY}`] = save.reply
    await open()
    button('Partners').click()
    await flushPromises()
    await wrapper!.setProps({ familyId: OTHER })
    await flushPromises()
    save.answer(refusal(404, 'family.not_found'))
    await flushPromises()

    expect(text()).toContain('Natalia Petrenko')
    expect(text()).not.toContain('Andrii Kovalenko')
    expect(text()).not.toContain('no longer in the archive')
  })

  it('leaves a reopened editor alone when the earlier opening’s answer lands', async () => {
    const save = held()
    replies[`PATCH /families/${FAMILY}`] = save.reply
    await open()
    button('Remove Liudmyla Sydorenko from the family').click()
    await flushPromises()
    await wrapper!.setProps({ show: false })
    await wrapper!.setProps({ show: true })
    await flushPromises()
    save.answer(Response.json(familyOut({ partner2: null, children: [] })))
    await flushPromises()

    // The reopened editor shows what it loaded itself, not the earlier answer.
    expect(text()).toContain('Liudmyla Sydorenko')
    expect(text()).toContain('Andrii Kovalenko')
    // The archive did change: the page behind still refetches.
    expect(wrapper!.emitted('changed')).toHaveLength(1)
  })

  it('says a graph rule in words on the control that caused it', async () => {
    replies[`PATCH /families/${FAMILY}/children/${IRYNA}`] = () =>
      refusal(422, 'family.too_many_birth_parents', { path: 'relation2' })
    await open()
    wrapper!.findAllComponents(SelectChip)[1]!.vm.$emit('update:modelValue', 'birth')
    await flushPromises()

    const iryna = [...document.body.querySelectorAll('li')].find((li) =>
      li.textContent?.includes('Iryna'),
    )!
    expect(iryna.querySelector('[role="alert"]')?.textContent).toContain(
      'That would give someone a third birth parent',
    )
    expect(text()).not.toContain('server words')
  })

  it('offers the existing family when a linked partner already has one with the other', async () => {
    replies[`PATCH /families/${FAMILY}`] = () =>
      refusal(409, 'family.duplicate_pair', { family_id: OTHER, path: 'partner2_id' })
    replies['GET /people'] = () =>
      Response.json({
        items: [summary(NATALIA, 'Natalia', 'Petrenko')],
        total: 1,
        has_more: false,
        next_cursor: null,
      })
    replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut({ partner2: null }))
    vi.useFakeTimers()
    await open()
    button('Link a partner').click()
    await flushPromises()
    const search = document.body.querySelector<HTMLInputElement>(
      'input[placeholder="Search by name, any script"]',
    )!
    search.value = 'Nat'
    search.dispatchEvent(new Event('input'))
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    button('Natalia Petrenko1926–2009').click()
    await flushPromises()

    expect(await sent('PATCH').at(-1)!.json()).toEqual({
      partner2_id: NATALIA,
      children_relation: 'birth',
    })
    expect(text()).toContain('These two are already partners in another family.')
    button('Open the existing family').click()
    await flushPromises()
    expect(wrapper!.emitted('update:familyId')).toEqual([[OTHER]])
    expect(sent('GET').map(route)).toContain(`GET /families/${OTHER}`)
  })

  async function linkNatalia(answer?: 'Yes' | 'No — a separate couple') {
    replies['GET /people'] = () =>
      Response.json({
        items: [summary(NATALIA, 'Natalia', 'Petrenko')],
        total: 1,
        has_more: false,
        next_cursor: null,
      })
    replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut({ partner2: null }))
    vi.useFakeTimers()
    await open()
    button('Link a partner').click()
    await flushPromises()
    if (answer) button(answer).click()
    const search = document.body.querySelector<HTMLInputElement>(
      'input[placeholder="Search by name, any script"]',
    )!
    search.value = 'Nat'
    search.dispatchEvent(new Event('input'))
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    button('Natalia Petrenko1926–2009').click()
    await flushPromises()
  }

  it('asks whether the children are theirs too instead of a relation to them', async () => {
    replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut({ partner2: null }))
    await open()
    button('Link a partner').click()
    await flushPromises()
    expect(text()).toContain('Are these children theirs too?')
    expect(text()).not.toContain('Their relation to the children')
    expect(button('Yes').getAttribute('aria-checked')).toBe('true')
    expect(() => button('Step')).toThrow()
  })

  it('links a partner whose children they are too as their parent in one request', async () => {
    await linkNatalia('Yes')

    const changes = sent('PATCH')
    expect(changes.map(route)).toEqual([`PATCH /families/${FAMILY}`])
    expect(await changes[0]!.json()).toEqual({ partner2_id: NATALIA, children_relation: 'birth' })
  })

  it('says, while it is open, that a partner is the other’s own ancestor', async () => {
    const warning = {
      code: 'family.partner_is_relative',
      message: 'Petro Kovalenko is Liudmyla Sydorenko’s grandfather',
      family_id: FAMILY,
      ancestor_id: PETRO,
      descendant_id: LIUDMYLA,
    }
    replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut({ warnings: [warning] }))
    await open()
    expect(text()).toContain(
      'Saved all the same: Petro Kovalenko is Liudmyla Sydorenko’s grandfather.',
    )
  })

  it('makes a separate couple with the partner already there and leaves this family alone', async () => {
    const message = 'Petro Kovalenko is Natalia Petrenko’s grandfather'
    const warning = {
      code: 'family.partner_is_relative',
      message,
      family_id: OTHER,
      ancestor_id: PETRO,
      descendant_id: NATALIA,
    }
    replies[`POST /people/${PETRO}/relatives`] = () =>
      Response.json({
        person: summary(NATALIA, 'Natalia', 'Petrenko'),
        family: otherFamily({ warnings: [warning] }),
      })
    mocks.warning.mockReset()
    await linkNatalia('No — a separate couple')
    expect(mocks.warning).toHaveBeenCalledWith(`Saved all the same: ${message}.`)

    const changes = sent().filter((request) => request.method !== 'GET')
    expect(changes.map(route)).toEqual([`POST /people/${PETRO}/relatives`])
    expect(await changes[0]!.json()).toEqual({ relation: 'partner', person_id: NATALIA })
    expect(mocks.success).toHaveBeenCalledWith(
      'Petro Kovalenko and Natalia Petrenko are a couple in a new family; this family is unchanged.',
    )
    expect(wrapper!.emitted('changed')).toEqual([[{ familyId: FAMILY, deleted: false }]])
    // This family still shows its children, and no partner in the empty slot.
    expect(text()).toContain('Iryna Kovalenko')
    expect(text()).not.toContain('Natalia Petrenko')
  })

  it('links a partner into a family without children with no question', async () => {
    replies[`GET /families/${FAMILY}`] = () =>
      Response.json(familyOut({ partner2: null, children: [] }))
    await open()
    button('Link a partner').click()
    await flushPromises()
    expect(text()).not.toContain('Are these children theirs too?')
  })

  it('offers no Step when linking a child', async () => {
    await open()
    button('Link a child').click()
    await flushPromises()
    expect(text()).toContain('Child relation')
    for (const label of ['Birth', 'Adopted', 'Foster']) expect(button(label)).toBeTruthy()
    expect(() => button('Step')).toThrow()
  })

  it('adds a new child to this family through the add form, then lists it', async () => {
    const OSTAP = '01a1556d-0000-7000-8000-0000000000c3'
    const ostap = summary(OSTAP, 'Ostap', 'Kovalenko', 'male')
    replies['GET /me/home-person'] = () => Response.json({ person: null })
    replies['GET /people'] = () =>
      Response.json({ items: [], total: 3, has_more: false, next_cursor: null })
    replies[`GET /people/${PETRO}`] = () =>
      Response.json({
        ...summary(PETRO, 'Petro', 'Kovalenko', 'male'),
        relatives: { parents: [], siblings: [], step_parents: [], families: [] },
      })
    replies[`POST /people/${PETRO}/relatives`] = () => {
      const withOstap = familyOut({
        children: [...familyOut().children, member(ostap, 2, 'adopted')],
      })
      replies[`GET /families/${FAMILY}`] = () => Response.json(withOstap)
      return Response.json({ person: ostap, family: withOstap }, { status: 201 })
    }
    await open()
    expect(button('Link a child')).toBeTruthy()
    button('Add a new child').click()
    await flushPromises()

    const dialogs = [...document.body.querySelectorAll('dialog[open]')]
    expect(dialogs).toHaveLength(2)
    // The add form opens over the editor.
    const form = dialogs[1]!
    expect(form.textContent).toContain('Add a new child')
    expect(form.textContent).toContain('Child of Petro Kovalenko and Liudmyla Sydorenko')
    // The family is chosen already: no relation, no who, no other parent to pick.
    expect(form.textContent).not.toContain('Other parent')
    expect(form.textContent).not.toContain('Existing person')
    for (const label of ['Birth', 'Adopted', 'Foster'])
      expect(buttonNamed(label, form)).toBeTruthy()
    buttonNamed('Adopted', form).click()
    const given = form.querySelector<HTMLInputElement>('input[placeholder="e.g. Mykola"]')!
    given.value = 'Ostap'
    given.dispatchEvent(new Event('input'))
    await flushPromises()
    buttonNamed('Save', form).click()
    await flushPromises()

    const posted = sent('POST')
    expect(posted.map(route)).toEqual([`POST /people/${PETRO}/relatives`])
    expect(await posted[0]!.json()).toMatchObject({
      relation: 'child',
      family_id: FAMILY,
      child_relation: 'adopted',
      person: { names: [{ given: 'Ostap' }] },
    })
    expect(wrapper!.emitted('changed')).toEqual([[{ familyId: FAMILY, deleted: false }]])
    const children = [...document.body.querySelectorAll('.fam-family__child .fam-row-title')]
    expect(children.map((row) => row.textContent)).toEqual([
      'Iryna Kovalenko',
      'Andrii Kovalenko',
      'Ostap Kovalenko',
    ])
  })

  it('offers no new child in a family without partners: there is nobody to add it through', async () => {
    replies[`GET /families/${FAMILY}`] = () =>
      Response.json(familyOut({ partner1: null, partner2: null }))
    await open()
    expect(button('Link a child')).toBeTruthy()
    expect(() => button('Add a new child')).toThrow()
  })

  it('closes when removing a child took the family with it', async () => {
    replies[`DELETE /families/${FAMILY}/children/${IRYNA}`] = () =>
      Response.json({ ok: true, family_deleted: true })
    await open()
    button('Remove Iryna Kovalenko from the family').click()
    await flushPromises()

    expect(wrapper!.emitted('update:show')).toEqual([[false]])
    expect(wrapper!.emitted('changed')).toEqual([[{ familyId: FAMILY, deleted: true }]])
  })

  it('names the events that go and the people who stay before deleting', async () => {
    replies[`DELETE /families/${FAMILY}`] = () => Response.json({ ok: true })
    await open()
    button('Delete family').click()
    await flushPromises()

    expect(text()).toContain('Its events go with it: Marriage · 12 Oct 1947, Divorce · 1980.')
    expect(text()).toContain(
      'Petro and Liudmyla and their 2 children stay in the archive; only the links of this family go.',
    )
    button('Delete').click()
    await flushPromises()
    expect(sent('DELETE').map(route)).toEqual([`DELETE /families/${FAMILY}`])
    expect(wrapper!.emitted('update:show')).toEqual([[false]])
  })

  describe('evidence for a child’s link', () => {
    const CITED = '01a1556d-0000-7000-8000-0000000c0001'
    const withEvidence = () =>
      familyOut({
        children: [
          member(summary(IRYNA, 'Iryna', 'Kovalenko'), 0, 'adopted'),
          member(summary(ANDRII, 'Andrii', 'Kovalenko', 'male'), 1, 'birth', [
            citationOut(CITED, S1, { page: 'ark. 45', quality: 'primary' }),
          ]),
        ],
      })
    const andrii = () =>
      [...document.body.querySelectorAll<HTMLElement>('.fam-family__child')].find((li) =>
        li.textContent?.includes('Andrii'),
      )!
    const loads = () =>
      sent('GET').filter((request) => route(request) === `GET /families/${FAMILY}`)

    beforeEach(() => {
      replies['GET /sources'] = () => sourcePage([summaryOf(S4)])
    })

    async function startAdding() {
      buttonNamed('Evidence', andrii()).click()
      await flushPromises()
      buttonNamed('Add evidence', andrii()).click()
      await flushPromises()
    }
    async function pickS4() {
      await typeInto('Search sources', 'letter', andrii())
      await settle()
      andrii().querySelector<HTMLButtonElement>('.fam-cite-pick__results button')!.click()
      await flushPromises()
    }

    it('adds a citation for the link, then reloads the family', async () => {
      replies['POST /citations'] = () => Response.json({}, { status: 201 })
      await open()
      replies[`GET /families/${FAMILY}`] = () =>
        Response.json(
          familyOut({
            children: [
              member(summary(IRYNA, 'Iryna', 'Kovalenko'), 0, 'adopted'),
              member(summary(ANDRII, 'Andrii', 'Kovalenko', 'male'), 1, 'birth', [
                citationOut(CITED, S4, { page: 'ark. 12' }),
              ]),
            ],
          }),
        )
      await startAdding()
      expect(andrii().textContent).toContain('No record shows this link yet.')
      await pickS4()
      await typeInto('Page', 'ark. 12', andrii())
      buttonNamed('Add evidence', andrii()).click()
      await flushPromises()

      const [request, ...more] = sent('POST')
      expect(more).toEqual([])
      expect(await request!.json()).toEqual({
        source_id: S4_ID,
        page: 'ark. 12',
        quality: null,
        excerpt: null,
        note: null,
        family_id: FAMILY,
        child_id: ANDRII,
      })
      expect(loads()).toHaveLength(2)
      expect(andrii().textContent).toContain('Evidence · 1')
      expect(andrii().textContent).toContain('ark. 12')
      expect(andrii().querySelector('.fam-family__evidence-form')).toBeNull()
      expect(wrapper!.emitted('changed')).toEqual([[{ familyId: FAMILY, deleted: false }]])
    })

    it('sends one change at a time while evidence is being added', async () => {
      const save = held()
      replies['POST /citations'] = save.reply
      await open()
      await startAdding()
      await pickS4()
      buttonNamed('Add evidence', andrii()).click()
      buttonNamed('Add evidence', andrii()).click()
      button('Move Andrii Kovalenko up').click()
      await flushPromises()
      save.answer(Response.json({}, { status: 201 }))
      await flushPromises()

      expect(
        sent()
          .filter((request) => request.method !== 'GET')
          .map(route),
      ).toEqual(['POST /citations'])
    })

    it('asks for a new source’s title before sending', async () => {
      await open()
      await startAdding()
      buttonNamed('New source', andrii()).click()
      await flushPromises()
      buttonNamed('Add evidence', andrii()).click()
      await flushPromises()

      expect(sent('POST')).toEqual([])
      expect(control('Source title', andrii()).closest('.ik-field')!.textContent).toContain(
        'Give the source a title',
      )
    })

    it('shows the server’s message for a new source’s title on that field', async () => {
      replies['POST /citations'] = () =>
        Response.json(
          { detail: [{ loc: ['body', 'source', 'title'], msg: 'Title is too long' }] },
          { status: 422 },
        )
      await open()
      await startAdding()
      buttonNamed('New source', andrii()).click()
      await flushPromises()
      await typeInto('Source title', 'Metric book', andrii())
      buttonNamed('Add evidence', andrii()).click()
      await flushPromises()

      const field = control('Source title', andrii()).closest('.ik-field')!
      expect(field.textContent).toContain('Title is too long')
      expect(andrii().querySelector('.fam-family__evidence-body > [role="alert"]')).toBeNull()
    })

    it('gives the confirmation the focus', async () => {
      replies[`GET /families/${FAMILY}`] = () => Response.json(withEvidence())
      await openLive()
      buttonNamed('Evidence · 1', andrii()).click()
      await flushPromises()
      buttonNamed(`Remove the citation of S1 ${S1.title}`, andrii()).click()
      await opened()
      expect(focusedPopup()).toContain('no longer shows Andrii Kovalenko as a child')
    })

    it('removes evidence after a confirmation that names it, then reloads', async () => {
      replies[`GET /families/${FAMILY}`] = () => Response.json(withEvidence())
      const done = held()
      replies[`DELETE /citations/${CITED}`] = done.reply
      await open()
      buttonNamed('Evidence · 1', andrii()).click()
      await flushPromises()
      buttonNamed(`Remove the citation of S1 ${S1.title}`, andrii()).click()
      await flushPromises()
      expect(text()).toContain('S1, ark. 45 no longer shows Andrii Kovalenko as a child')
      replies[`GET /families/${FAMILY}`] = () => Response.json(familyOut())
      button('Remove').click()
      button('Remove').click()
      await flushPromises()
      done.answer(Response.json({ ok: true }))
      await flushPromises()

      expect(sent('DELETE').map(route)).toEqual([`DELETE /citations/${CITED}`])
      expect(loads()).toHaveLength(2)
      expect(text()).not.toContain('no longer shows Andrii')
      expect(andrii().textContent).toContain('No record shows this link yet.')
    })
  })
})
