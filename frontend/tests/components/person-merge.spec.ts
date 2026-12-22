import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The family editor inside the page says what it did in a message (the app's provider).
// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { ActionMenu } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { Person, User } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import PersonView from '../../src/views/people/PersonView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { dateOf, personEvent, personName, personRecord, summary } from '../support/proofFixtures'
import { path, requests } from '../support/sources'

// Mykola entered twice: the page's record, born 1921, and a Latin
// duplicate born 1922 that the person search finds.
const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
const TWIN = '01a1556d-2276-7528-824d-ed9b3df1de99'

const mykola = (): Person =>
  personRecord({
    id: mykolaTree.focus_id,
    events: [personEvent({ type: 'birth', date: dateOf(1921) })],
  })
const twin = (): Person =>
  personRecord({
    id: TWIN,
    display_name: 'Микола Коваленко',
    given: 'Микола',
    surname: 'Коваленко',
    lifespan: '1922 – 1998',
    names: [personName({ display: 'Микола Коваленко', given: 'Микола', surname: 'Коваленко' })],
    events: [personEvent({ type: 'birth', date: dateOf(1922) })],
  })
/** The twin after the merge: both births, a conflict. */
const after = (): Person => {
  const record = twin()
  return {
    ...record,
    conflicts: ['birth'],
    conflict: true,
    events: [
      personEvent({ type: 'birth', date: dateOf(1922) }),
      personEvent({ type: 'birth', date: dateOf(1921), preferred: false }),
    ],
  }
}
const MOVES = {
  names: 1,
  names_same: 0,
  events: 1,
  events_same: 0,
  families: 0,
  families_joined: 0,
  parents: 0,
  citations: 0,
  media: 0,
  portrait: 'none',
  biography: 'joined',
  home: 0,
  missing_media: 1,
}

let previewReply: () => Response
let pageRecord: () => Person
let mergeReply: () => Response | Promise<Response>
let wrapper: ReturnType<typeof mount> | null = null
let router: ReturnType<typeof createRouter>

function respond(input: unknown, init?: RequestInit): Response | Promise<Response> {
  const route = path(input)
  const method = init?.method ?? 'GET'
  if (route === '/tree')
    return Response.json({ ...mykolaTree, mode: 'family', total: mykolaTree.people.length })
  if (route === '/me/tree-settings')
    return Response.json({ mode: 'all', newer_on_top: true, family_sides: true })
  if (route === '/me/home-person') return Response.json({ person: null })
  if (route.endsWith('/merge-preview')) return previewReply()
  if (route.endsWith('/merge')) return mergeReply()
  if (route === `/people/${TWIN}`) return Response.json(twin())
  if (route === `/people/${mykolaTree.focus_id}`) return Response.json(pageRecord())
  if (route === '/people' && method === 'GET')
    return Response.json({
      items: [
        summary({ id: mykolaTree.focus_id, display_name: 'Mykola Kovalenko' }),
        summary({ id: TWIN, display_name: 'Микола Коваленко', lifespan: '1922 – 1998' }),
      ],
      total: 2,
      has_more: false,
      next_cursor: null,
    })
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

const sent = (method: string, route: string) =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )
function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => (b.getAttribute('aria-label') ?? b.textContent?.replace(/\s+/g, ' ').trim()) === label,
  )
}
const modalText = () =>
  [...document.body.querySelectorAll('dialog[open]')]
    .map((modal) => modal.textContent ?? '')
    .join(' ')

async function open(id: string = mykolaTree.focus_id) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/people/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/people/${id}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

async function pickTheTwin() {
  wrapper!.findComponent(ActionMenu).vm.$emit('select', 'merge')
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await flushPromises()
  const offered = [...document.body.querySelectorAll('dialog[open] [aria-label$="1998"]')].map(
    (row) => row.getAttribute('aria-label'),
  )
  // Never the person themself.
  expect(offered).toEqual(['Микола Коваленко, 1922 – 1998'])
  document.body
    .querySelector<HTMLElement>('dialog[open] [aria-label="Микола Коваленко, 1922 – 1998"]')!
    .click()
  await flushPromises()
}

beforeEach(() => {
  document.body.innerHTML = ''
  pageRecord = mykola
  previewReply = () =>
    Response.json({
      person: after(),
      moves: MOVES,
      warnings: [],
      dropped: [],
      relation_conflicts: [],
    })
  mergeReply = () =>
    Response.json({
      person: after(),
      moves: MOVES,
      warnings: [],
      dropped: [],
      relation_conflicts: [],
    })
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) =>
    respond(input, init),
  )
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'editor',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'editor' }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('merging a duplicate person', () => {
  it('picks the other person, compares them, shows the preview, then merges once', async () => {
    let answer: (response: Response) => void = () => {}
    mergeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await pickTheTwin()

    // Side by side: the page's person goes, the picked one stays.
    const sides = [...document.body.querySelectorAll('dialog[open] section[aria-label]')].map(
      (side) => side.getAttribute('aria-label'),
    )
    expect(sides.slice(0, 2)).toEqual(['Merged and deleted', 'Stays'])
    const text = modalText()
    expect(text).toContain('Mykola Petrovych Kovalenko')
    expect(text).toContain('Микола Коваленко')
    // The preview: what moves, the conflict it creates, and that it is final.
    expect(text).toContain('1 name becomes another name of Микола Коваленко')
    expect(text).toContain('1 event moves to Микола Коваленко')
    expect(text).toContain(
      '1 missing file of an import will attach to Микола Коваленко when uploaded',
    )
    expect(text).toContain('Birth year 1922 or 1921')
    expect(text).toContain('A merge cannot be undone.')
    const previews = sent('POST', `/people/${mykolaTree.focus_id}/merge-preview`)
    expect(previews).toHaveLength(1)
    expect(await previews[0]!.json()).toEqual({ into: TWIN })
    expect(sent('POST', `/people/${mykolaTree.focus_id}/merge`)).toHaveLength(0)

    buttons('Merge').at(-1)!.click()
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    expect(
      buttons('Cancel').find((button) => !button.closest('dialog:not([open])'))!.disabled,
    ).toBe(true)
    answer(Response.json({ person: after(), moves: MOVES, dropped: [], relation_conflicts: [] }))
    await flushPromises()

    const merges = sent('POST', `/people/${mykolaTree.focus_id}/merge`)
    expect(merges).toHaveLength(1)
    expect(await merges[0]!.json()).toEqual({ into: TWIN })
    expect(router.currentRoute.value.path).toBe(`/people/${TWIN}`)
  })

  it('lists what the other record loses, and that the biographies are joined', async () => {
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [],
        dropped: [
          { field: 'sex', kept: 'male', other: 'female', about: null },
          { field: 'living', kept: 'deceased', other: 'living', about: null },
          { field: 'call_name', kept: 'Thomas', other: 'Woodrow', about: 'Thomas Woodrow' },
          { field: 'family_kind', kept: 'married', other: 'partners', about: 'Hanna Bondar' },
        ],
      })
    await open()
    await pickTheTwin()
    for (const line of [
      'The biography is added after the one of Микола Коваленко',
      'Sex: Male stays, Female is dropped',
      'Living: Deceased stays, Living is dropped',
      'Goes by, for Thomas Woodrow: Thomas stays, Woodrow is dropped',
      'Family with Hanna Bondar: Married stays, Partners is dropped',
    ])
      expect(modalText()).toContain(line)
  })

  it('says when the portrait of the merged person is dropped, and only then', async () => {
    const line =
      'Portrait: the one of Микола Коваленко stays; the other is dropped, its photo moves'
    let portrait = 'kept'
    previewReply = () =>
      Response.json({
        person: after(),
        moves: { ...MOVES, portrait },
        warnings: [],
        dropped: [],
        relation_conflicts: [],
      })
    pageRecord = () => ({ ...mykola(), portrait_url: null })
    await open()
    await pickTheTwin()
    expect(modalText()).not.toContain('Portrait:')

    wrapper!.unmount()
    document.body.innerHTML = ''
    pageRecord = () => ({ ...mykola(), portrait_url: '/api/people/p/portrait?v=1' })
    await open()
    await pickTheTwin()
    expect(modalText()).toContain(line)

    // Taken by the one that stays: nothing is dropped.
    wrapper!.unmount()
    document.body.innerHTML = ''
    portrait = 'taken'
    await open()
    await pickTheTwin()
    expect(modalText()).toContain('takes the portrait')
    expect(modalText()).not.toContain('Portrait:')
  })

  it('tells two people of the same name apart by their years, or by what happens to them', async () => {
    const namesake = (lifespan: string) => ({ ...twin(), id: mykolaTree.focus_id, lifespan })
    pageRecord = () => namesake('1921 – 1998')
    await open()
    await pickTheTwin()
    expect(modalText()).toContain('1 event moves to Микола Коваленко (1922 – 1998)')
    expect(modalText()).toContain(
      'Микола Коваленко (1921 – 1998) is deleted; links to it open Микола Коваленко (1922 – 1998).',
    )
    expect(buttons('Keep Микола Коваленко (1921 – 1998) instead')).toHaveLength(1)

    wrapper!.unmount()
    document.body.innerHTML = ''
    pageRecord = () => namesake('1922 – 1998')
    await open()
    await pickTheTwin()
    expect(modalText()).toContain('1 event moves to the record that stays')
    expect(modalText()).toContain(
      'The record that goes is deleted; links to it open the record that stays.',
    )
    expect(buttons('Keep the other one instead')).toHaveLength(1)
  })

  it('says before the merge when it makes partners of an ancestor and a descendant', async () => {
    const message = 'Петро Коваленко is Микола Коваленко’s grandfather'
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        dropped: [],
        relation_conflicts: [],
        warnings: [
          {
            code: 'family.partner_is_relative',
            message,
            family_id: 'f',
            ancestor_id: 'a',
            descendant_id: TWIN,
          },
        ],
      })
    await open()
    await pickTheTwin()
    expect(modalText()).toContain(
      `After the merge: ${message}, and the two are partners. The merge is allowed all the same.`,
    )
  })

  it('says so when the two are both children of one family, and asks the same way', async () => {
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [
          {
            family_id: 'fam',
            child_id: TWIN,
            child_name: 'Микола Коваленко',
            parent_id: 'petro',
            parent_name: 'Петро Коваленко',
            co_parent_name: 'Ольга Коваленко',
            kept: 'birth',
            other: 'adopted',
            chosen: 'birth',
          },
        ],
      })
    await open()
    await pickTheTwin()
    expect(modalText()).toContain('are both children of one family')
    expect(modalText()).not.toContain('Two families of one couple')
    buttons('Adopted').at(-1)!.click()
    await flushPromises()
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    const merges = sent('POST', `/people/${mykolaTree.focus_id}/merge`)
    expect(await merges[0]!.json()).toEqual({
      into: TWIN,
      relations: [{ family_id: 'fam', child_id: TWIN, parent_id: 'petro', relation: 'adopted' }],
    })
  })

  it('names the other parent where one child and parent are asked about in two families, and keeps the answers apart', async () => {
    const row = {
      child_id: TWIN,
      child_name: 'Микола Коваленко',
      parent_id: 'petro',
      parent_name: 'Петро Коваленко',
      other: 'adopted',
    }
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [
          { ...row, family_id: 'one', co_parent_name: 'Ольга', kept: 'birth', chosen: 'birth' },
          { ...row, family_id: 'two', co_parent_name: 'Марія', kept: 'foster', chosen: 'foster' },
        ],
      })
    await open()
    await pickTheTwin()
    const groups = [...document.body.querySelectorAll<HTMLElement>('dialog[open] fieldset')]
    expect(groups.map((group) => group.textContent)).toEqual([
      expect.stringContaining('child of Петро Коваленко with Ольга'),
      expect.stringContaining('child of Петро Коваленко with Марія'),
    ])
    buttons('Adopted').at(-1)!.click()
    await flushPromises()
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    const merges = sent('POST', `/people/${mykolaTree.focus_id}/merge`)
    expect((await merges[0]!.json()).relations).toEqual([
      { family_id: 'one', child_id: TWIN, parent_id: 'petro', relation: 'birth' },
      { family_id: 'two', child_id: TWIN, parent_id: 'petro', relation: 'adopted' },
    ])
  })

  it.each([
    ['no other parent', null],
    ['one spelling of the other parent', 'Ольга Коваленко'],
  ])('numbers the families where %s cannot tell them apart', async (_case, coParent) => {
    const row = {
      child_id: TWIN,
      child_name: 'Микола Коваленко',
      parent_id: 'petro',
      parent_name: 'Петро Коваленко',
      co_parent_name: coParent,
      kept: 'birth',
      other: 'adopted',
      chosen: 'birth',
    }
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [
          { ...row, family_id: 'one' },
          { ...row, family_id: 'two' },
        ],
      })
    await open()
    await pickTheTwin()
    const groups = [...document.body.querySelectorAll<HTMLElement>('dialog[open] fieldset')]
    expect(groups.map((group) => group.textContent)).toEqual([
      expect.stringContaining('child of Петро Коваленко in family 1 of 2'),
      expect.stringContaining('child of Петро Коваленко in family 2 of 2'),
    ])
    const labelled = [...document.body.querySelectorAll('dialog[open] fieldset [aria-label]')]
    expect(labelled.map((control) => control.getAttribute('aria-label'))).toEqual([
      expect.stringContaining('in family 1 of 2'),
      expect.stringContaining('in family 2 of 2'),
    ])
  })

  it('explains both kinds of disagreement when a merge has both', async () => {
    const row = {
      family_id: 'fam',
      parent_id: 'petro',
      parent_name: 'Петро Коваленко',
      co_parent_name: 'Ольга Коваленко',
      kept: 'birth',
      other: 'adopted',
      chosen: 'birth',
    }
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [
          { ...row, child_id: TWIN, child_name: 'Микола Коваленко' },
          {
            ...row,
            family_id: 'fam3',
            child_id: TWIN,
            child_name: 'Микола Коваленко',
            parent_id: 'olha',
            parent_name: 'Ольга Коваленко',
            co_parent_name: 'Петро Коваленко',
          },
          { ...row, family_id: 'fam2', child_id: 'ivan', child_name: 'Іван Коваленко' },
        ],
      })
    await open()
    await pickTheTwin()
    expect(modalText()).toContain('are both children of one family')
    expect(modalText()).toContain('Two families of one couple')
    expect(modalText()).toContain('The answer of the person who stays is preselected')
    expect(modalText()).not.toContain(' with Ольга')
    expect(modalText()).not.toContain(' in family ')
  })

  it('asks which claim to keep where the joined families disagree on a child, and sends it', async () => {
    // Audit 2 B-P2-3: no stored conflict, the member picks at the merge.
    const conflict = {
      family_id: 'fam',
      child_id: 'ivan',
      child_name: 'Іван Коваленко',
      parent_id: TWIN,
      parent_name: 'Микола Коваленко',
      co_parent_name: 'Ольга Коваленко',
      kept: 'birth',
      other: 'adopted',
      chosen: 'birth',
    }
    previewReply = () =>
      Response.json({
        person: after(),
        moves: MOVES,
        warnings: [],
        relation_conflicts: [conflict],
      })
    await open()
    await pickTheTwin()
    const group = document.body.querySelector<HTMLElement>('dialog[open] fieldset')!
    expect(group.textContent).toContain('Іван Коваленко, child of Микола Коваленко')
    expect(modalText()).not.toContain('are both children of one family')
    const radios = [...group.querySelectorAll<HTMLElement>('[role="radio"]')]
    expect(radios.map((radio) => radio.textContent?.trim())).toEqual(['Birth', 'Adopted'])
    expect(radios.map((radio) => radio.getAttribute('aria-checked'))).toEqual(['true', 'false'])
    radios[1]!.click()
    await flushPromises()

    buttons('Merge').at(-1)!.click()
    await flushPromises()
    const merges = sent('POST', `/people/${mykolaTree.focus_id}/merge`)
    expect(merges).toHaveLength(1)
    expect(await merges[0]!.json()).toEqual({
      into: TWIN,
      relations: [{ family_id: 'fam', child_id: 'ivan', parent_id: TWIN, relation: 'adopted' }],
    })
  })

  it('keeps the page’s person instead when asked: the preview and the merge go the other way', async () => {
    await open()
    await pickTheTwin()
    buttons('Keep Mykola Kovalenko instead').at(-1)!.click()
    await flushPromises()
    expect(sent('POST', `/people/${TWIN}/merge-preview`)).toHaveLength(1)
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    const merges = sent('POST', `/people/${TWIN}/merge`)
    expect(merges).toHaveLength(1)
    expect(await merges[0]!.json()).toEqual({ into: mykolaTree.focus_id })
    expect(router.currentRoute.value.path).toBe(`/people/${mykolaTree.focus_id}`)
  })

  it('shows a refused merge and offers no Merge button that could send it', async () => {
    previewReply = () =>
      Response.json(
        {
          detail: {
            code: 'person.merge_loop',
            message:
              "One of them is the other's ancestor: merged, the person would be their own ancestor",
            params: { path: 'into' },
          },
        },
        { status: 422 },
      )
    await open()
    await pickTheTwin()
    expect(modalText()).toContain("One of them is the other's ancestor")
    expect(buttons('Merge').at(-1)!.disabled).toBe(true)
    expect(sent('POST', `/people/${mykolaTree.focus_id}/merge`)).toHaveLength(0)
  })

  const TWIN_ROW = {
    id: TWIN,
    display_name: 'Микола Коваленко',
    birth_year: 1922,
    reason: 'years',
  } as const
  it('offers a possible duplicate in Research: Compare opens the comparison straight away', async () => {
    const withDuplicate = (): Person => ({
      ...mykola(),
      possible_duplicates: [TWIN_ROW],
      suggestions: [{ key: `duplicate-${TWIN}`, kind: 'duplicate', duplicate: TWIN_ROW }],
    })
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) =>
      path(input) === `/people/${mykolaTree.focus_id}` && (init?.method ?? 'GET') === 'GET'
        ? Response.json(withDuplicate())
        : respond(input, init),
    )
    await open()
    expect(document.body.textContent).toContain('Possible duplicate: Микола Коваленко (b. 1922)')
    buttons('Compare')[0]!.click()
    await flushPromises()
    const text = modalText()
    expect(text).toContain('What the merge does')
    expect(text).toContain('Birth year 1922 or 1921')
    const previews = sent('POST', `/people/${mykolaTree.focus_id}/merge-preview`)
    expect(previews).toHaveLength(1)
    expect(await previews[0]!.json()).toEqual({ into: TWIN })
  })

  it('hides a possible duplicate for good with Not a duplicate', async () => {
    const withDuplicate = (): Person => ({
      ...mykola(),
      possible_duplicates: [TWIN_ROW],
      suggestions: [{ key: `duplicate-${TWIN}`, kind: 'duplicate', duplicate: TWIN_ROW }],
    })
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      if (route === `/people/${mykolaTree.focus_id}/not-duplicate`)
        return Response.json({ ...mykola(), possible_duplicates: [], suggestions: [] })
      if (route === `/people/${mykolaTree.focus_id}`) return Response.json(withDuplicate())
      return respond(input, init)
    })
    await open()
    buttons('Not a duplicate')[0]!.click()
    await flushPromises()
    const answers = sent('POST', `/people/${mykolaTree.focus_id}/not-duplicate`)
    expect(answers).toHaveLength(1)
    expect(await answers[0]!.json()).toEqual({ other: TWIN })
    expect(document.body.textContent).not.toContain('Possible duplicate')
    expect(sent('POST', `/people/${mykolaTree.focus_id}/merge`)).toHaveLength(0)
  })

  it('opens a merged person’s old link as the survivor, under the survivor’s address', async () => {
    const OLD = '01a1556d-2276-7528-824d-ed9b3df1de00'
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) =>
      path(input) === `/people/${OLD}` ? Response.json(twin()) : respond(input, init),
    )
    await open(OLD)
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${TWIN}`)
    expect(document.body.textContent).toContain('Микола Коваленко')
  })

  it('writes no «b.» for a birth without a date, and says so of an undated death', async () => {
    const life = () =>
      [...document.querySelectorAll('.person-head__life > div')].map((row) =>
        row.textContent?.replace(/\s+/g, ' ').trim(),
      )
    const undated = (type: 'birth' | 'death') => personEvent({ type, date: null })
    const record = (fields: Partial<Person>) => ({
      ...mykola(),
      birth: null,
      death: null,
      ...fields,
    })
    pageRecord = () => record({ birth: undated('birth') })
    await open()
    expect(life()).toEqual(['No dates recorded'])

    wrapper!.unmount()
    pageRecord = () => record({ birth: undated('birth'), death: undated('death') })
    await open()
    expect(life()).toEqual(['Died, no date recorded'])
  })
})
