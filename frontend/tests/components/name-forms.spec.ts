import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { Modal } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse, type User } from '../../src/api/client'
import NameFormsCard from '../../src/components/NameFormsCard.vue'
import { useAuthStore } from '../../src/stores/auth'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000w1'
const user = (role: string) =>
  ({
    id: '019f71aa-0000-7000-8000-000000000001',
    username: 'jordan',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role }],
    default_workspace_id: WORKSPACE,
  }) as unknown as User

const rule = (id: string, kind: string, name: string, son: string, daughter: string) => ({
  id,
  kind,
  name,
  son,
  daughter,
  updated_at: '2026-10-22T00:00:00Z',
})
let rules: { patronymics: unknown[]; surnames: unknown[] }
type Reply = (request: Request) => Response | Promise<Response>
let replies: Record<string, Reply>

const route = (request: Request) =>
  `${request.method} ${new URL(request.url).pathname.replace(/^\/api/, '')}`
function sent(): Request[] {
  return mocks.fetcher.mock.calls.map(
    ([input, init]) =>
      new Request(
        new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
        init,
      ),
  )
}
const changes = () => sent().filter((request) => request.method !== 'GET')
function button(label: string, root: ParentNode = document.body): HTMLButtonElement {
  const found = [...root.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}
function section(label: string): HTMLElement {
  return document.body.querySelector<HTMLElement>(`dialog[open] section[aria-label="${label}"]`)!
}
const rowTitles = (label: string) =>
  [...section(label).querySelectorAll('.fam-row-title')].map((row) => row.textContent?.trim())
// The rule form opens over the Name forms popup: the topmost dialog is the last one.
const dialogs = () => [...document.body.querySelectorAll<HTMLElement>('dialog[open]')]
const dialog = () => dialogs().at(-1) ?? null
async function fill(label: string, value: string) {
  const input = document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)
  if (!input) throw new Error(`no ${label} field`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

describe('Settings → Name forms', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    rules = {
      patronymics: [
        rule('p1', 'exact', 'Микола', 'Миколайович', 'Миколаївна'),
        rule('p2', 'ending', 'ій', 'ійович', 'іївна'),
        rule('p3', 'ending', '', 'ович', 'івна'),
      ],
      surnames: [{ id: 's1', masculine: 'ський', feminine: 'ська', updated_at: 'x' }],
    }
    replies = { 'GET /name-forms': () => Response.json(rules) }
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request = new Request(
        new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
        init,
      )
      const reply = replies[route(request)]
      return reply ? reply(request) : Response.json({})
    })
    setActivePinia(createPinia())
    useAuthStore().applyUser(user('owner'))
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
  })

  // The dialogs open now, by title (a closed one plays its leave transition on the page).
  const shown = () =>
    wrapper!
      .findAllComponents(Modal)
      .filter((card) => card.props('show'))
      .map((card) => card.props('title'))

  async function mountCard() {
    wrapper = mount(NameFormsCard, { attachTo: document.body })
    await flushPromises()
  }
  async function open() {
    await mountCard()
    button(useAuthStore().canWrite ? 'Edit name forms' : 'Show name forms').click()
    await flushPromises()
  }

  it('keeps Settings short: a count of the rules, and the rules themselves in a popup', async () => {
    await mountCard()
    expect(wrapper!.text()).toContain('3 patronymic rules · 1 surname rule')
    expect(section('Patronymics')).toBeNull()
    expect(document.body.querySelector('dialog[open] input[aria-label="Try a name"]')).toBeNull()

    button('Edit name forms').click()
    await flushPromises()
    const popup = dialog()!
    expect(popup.textContent).toContain('Name forms')
    expect(popup.contains(section('Patronymics'))).toBe(true)
    expect(rowTitles('Patronymics')).toEqual(['Микола', 'Ends with -ій', 'Any other name'])

    button('Close', popup).click()
    await flushPromises()
    expect(shown()).toEqual([])
  })

  it('edits a rule inside the popup and the count in Settings follows', async () => {
    replies['POST /name-forms/surnames'] = () =>
      Response.json(
        { id: 's2', masculine: 'цький', feminine: 'цька', updated_at: 'x' },
        { status: 201 },
      )
    await open()
    button('Add', section('Surnames')).click()
    await flushPromises()
    expect(shown()).toEqual(['Name forms', 'New surname rule'])
    await fill('Masculine ending', 'цький')
    await fill('Feminine ending', 'цька')
    rules.surnames.push({ id: 's2', masculine: 'цький', feminine: 'цька', updated_at: 'x' })
    button('Save', dialog()!).click()
    await flushPromises()
    expect(changes().map(route)).toEqual(['POST /name-forms/surnames'])
    // The rule form closed; the popup stays open with the new rule in it.
    expect(shown()).toEqual(['Name forms'])
    expect(rowTitles('Surnames')).toEqual(['-ський ↔ -ська', '-цький ↔ -цька'])
    expect(wrapper!.text()).toContain('3 patronymic rules · 2 surname rules')
  })

  it('tries a name in a field of the popup, like the popup’s other fields', async () => {
    await open()
    const field = document.body.querySelector<HTMLInputElement>(
      'dialog[open] input[aria-label="Try a name"]',
    )!
    // In the kit's dialog, which styles its controls, not on the bare page card.
    expect(dialog()!.contains(field)).toBe(true)
    // Its visible label names it, as on every kit FormField.
    expect([...(field.labels ?? [])].map((label) => label.textContent)).toEqual([
      expect.stringContaining('Try a name'),
    ])
  })

  it('reloads the rules on opening, and opens again with an empty search and try field', async () => {
    vi.useFakeTimers()
    replies['GET /name-forms/try'] = () =>
      Response.json({
        patronymic: null,
        surname: { masculine: 'Остап', feminine: 'Остап', rule_id: null },
        masculine: { given: null, candidates: [] },
        father: { given: null, candidates: [] },
      })
    await mountCard()
    const loads = () => sent().filter((request) => route(request) === 'GET /name-forms').length
    expect(loads()).toBe(1)
    // A rule added elsewhere since Settings opened shows in the popup.
    rules.surnames.push({ id: 's2', masculine: 'цький', feminine: 'цька', updated_at: 'x' })
    button('Edit name forms').click()
    await flushPromises()
    expect(loads()).toBe(2)
    expect(rowTitles('Surnames')).toEqual(['-ський ↔ -ська', '-цький ↔ -цька'])

    await fill('Search the rules', 'ськ')
    await fill('Try a name', 'Остап')
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    expect(document.body.querySelector('.fam-names__tried')).not.toBeNull()
    button('Close', dialog()!).click()
    await flushPromises()

    button('Edit name forms').click()
    await flushPromises()
    const value = (label: string) =>
      document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)?.value
    expect([value('Search the rules'), value('Try a name')]).toEqual(['', ''])
    expect(document.body.querySelector('.fam-names__tried')).toBeNull()
    expect(rowTitles('Surnames')).toHaveLength(2)
  })

  it('says on Settings when the rules could not be loaded, and Retry fills in the counts', async () => {
    let down = true
    replies['GET /name-forms'] = () =>
      down ? Response.json({ detail: 'down' }, { status: 500 }) : Response.json(rules)
    await mountCard()
    const alert = () => document.body.querySelector('[role="alert"]')?.textContent ?? ''
    expect(alert()).toContain('temporarily unavailable')
    expect(wrapper!.text()).not.toContain('patronymic rules')

    down = false
    button('Retry').click()
    await flushPromises()
    expect(alert()).toBe('')
    expect(wrapper!.text()).toContain('3 patronymic rules · 1 surname rule')
  })

  it('lists the patronymic and surname rules, and the search narrows both', async () => {
    await open()
    expect(rowTitles('Patronymics')).toEqual(['Микола', 'Ends with -ій', 'Any other name'])
    expect(rowTitles('Surnames')).toEqual(['-ський ↔ -ська'])
    await fill('Search the rules', 'ськ')
    expect(rowTitles('Patronymics')).toEqual([])
    expect(rowTitles('Surnames')).toEqual(['-ський ↔ -ська'])
  })

  it('adds a rule in the popup form, then shows the list again from the server', async () => {
    replies['POST /name-forms/patronymics'] = () =>
      Response.json(rule('p9', 'exact', 'Остап', 'Остапович', 'Остапівна'), { status: 201 })
    await open()
    button('Add', section('Patronymics')).click()
    await flushPromises()
    expect(dialog()?.textContent).toContain('New patronymic rule')

    // Nothing goes out with a form missing its forms.
    button('Save', dialog()!).click()
    await flushPromises()
    expect(changes()).toEqual([])
    expect(dialog()?.textContent).toContain('The father’s given name')

    await fill('Father’s given name', 'Остап')
    await fill('Son’s form', 'Остапович')
    await fill('Daughter’s form', 'Остапівна')
    rules.patronymics.unshift(rule('p9', 'exact', 'Остап', 'Остапович', 'Остапівна'))
    button('Save', dialog()!).click()
    await flushPromises()
    const [request] = changes()
    expect(route(request!)).toBe('POST /name-forms/patronymics')
    expect(await request!.json()).toEqual({
      kind: 'exact',
      name: 'Остап',
      son: 'Остапович',
      daughter: 'Остапівна',
    })
    expect(rowTitles('Patronymics')[0]).toBe('Остап')
  })

  it('says a rule for that name exists already on its field, and keeps the form', async () => {
    replies['POST /name-forms/surnames'] = () =>
      Response.json(
        {
          detail: {
            code: 'name_form.duplicate',
            message: 'x',
            params: { path: 'masculine', rule_id: 's1' },
          },
        },
        { status: 409 },
      )
    await open()
    button('Add', section('Surnames')).click()
    await flushPromises()
    await fill('Masculine ending', 'СЬКИЙ')
    await fill('Feminine ending', 'ська')
    button('Save', dialog()!).click()
    await flushPromises()
    expect(dialog()?.textContent).toContain('There is a rule for this already')
  })

  it('edits and deletes a rule from its row', async () => {
    replies['PATCH /name-forms/patronymics/p2'] = () =>
      Response.json(rule('p2', 'ending', 'ій', 'ійович', 'іївна-2'))
    replies['DELETE /name-forms/patronymics/p2'] = () => Response.json({ ok: true })
    await open()
    ;(section('Patronymics').querySelectorAll('.fam-row-title')[1] as HTMLElement).click()
    await flushPromises()
    expect(dialog()?.textContent).toContain('Edit patronymic rule')
    await fill('Daughter’s form', 'іївна-2')
    button('Save', dialog()!).click()
    await flushPromises()
    const [patch] = changes()
    expect(route(patch!)).toBe('PATCH /name-forms/patronymics/p2')
    expect(await patch!.json()).toMatchObject({ kind: 'ending', name: 'ій', daughter: 'іївна-2' })

    ;(section('Patronymics').querySelectorAll('.fam-row-title')[1] as HTMLElement).click()
    await flushPromises()
    button('Delete', dialog()!).click()
    await flushPromises()
    expect(changes().map(route).at(-1)).toBe('DELETE /name-forms/patronymics/p2')
  })

  it('lets a viewer read the rules but not change them', async () => {
    useAuthStore().applyUser(user('viewer'))
    await open()
    expect(rowTitles('Patronymics')).toHaveLength(3)
    expect(() => button('Add', section('Patronymics'))).toThrow()
    ;(section('Patronymics').querySelectorAll('.fam-row-title')[0] as HTMLElement).click()
    await flushPromises()
    // Only the popup with the rules: no rule form opens over it.
    expect(shown()).toEqual(['Name forms'])
  })

  it('tries a name and says what each rule makes of it', async () => {
    vi.useFakeTimers()
    replies['GET /name-forms/try'] = () =>
      Response.json({
        patronymic: { son: 'Миколайович', daughter: 'Миколаївна', rule_id: 'p1' },
        surname: { masculine: 'Микола', feminine: 'Микола', rule_id: null },
        masculine: { given: 'Микола', candidates: ['Микола'] },
        father: { given: null, candidates: [] },
      })
    await open()
    await fill('Try a name', 'Микола')
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    const asked = sent().find((request) => route(request) === 'GET /name-forms/try')!
    expect(new URL(asked.url).searchParams.get('name')).toBe('Микола')
    const text = document.body.querySelector('.fam-names__tried')?.textContent ?? ''
    expect(text).toContain('Миколайович / Миколаївна')
    expect(text).toContain('by Микола')
    expect(text).toContain('no rule fits: the same for both')
  })
})
