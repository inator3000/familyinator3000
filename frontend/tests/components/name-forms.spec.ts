import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import NameFormsCard from '../../src/components/NameFormsCard.vue'
import { useAuthStore } from '../../src/stores/auth'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000w1'
const user = (role: string) =>
  ({
    id: '019f71aa-0000-7000-8000-000000000001',
    username: 'misaka',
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
  return document.body.querySelector<HTMLElement>(`section[aria-label="${label}"]`)!
}
const rowTitles = (label: string) =>
  [...section(label).querySelectorAll('.fam-row-title')].map((row) => row.textContent?.trim())
const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]')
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

  async function open() {
    wrapper = mount(NameFormsCard, { attachTo: document.body })
    await flushPromises()
  }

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
    expect(dialog()).toBeNull()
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
