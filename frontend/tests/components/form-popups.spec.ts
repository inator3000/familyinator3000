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
import type { Person, User } from '../../src/api/contracts'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import EventDrawer from '../../src/components/EventDrawer.vue'
import { useAuthStore } from '../../src/stores/auth'
import { buttonNamed } from '../support/citations'
import { requestOf } from '../support/placePickerFixtures'
import { dateOf, personEvent, personName, personRecord } from '../support/proofFixtures'

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
const residence = personEvent({ type: 'residence', date: dateOf(1921) })
const record = personRecord({ events: [residence] })

let wrapper: ReturnType<typeof mount> | null = null

const sent = (method: string, path: string) =>
  mocks.fetcher.mock.calls
    .map(([input, init]) => requestOf(input, init))
    .filter((request) => request.method === method && new URL(request.url).pathname === path)

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = requestOf(input, init)
    const { pathname } = new URL(request.url)
    if (pathname === '/api/media')
      return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
    if (pathname.startsWith('/api/events/')) return Response.json(residence)
    if (pathname.startsWith('/api/people/')) return Response.json(record)
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'misaka',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'owner' }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

/** The popups on screen, bottom first, by the name they are announced with. */
function popups(): string[] {
  return [...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]')]
    .filter((dialog) => dialog.isConnected && dialog.style.display !== 'none')
    .map((dialog) => {
      const label = dialog.getAttribute('aria-label')
      const by = dialog.getAttribute('aria-labelledby')
      return (label ?? (by && document.getElementById(by)?.textContent) ?? '').trim()
    })
}

/** Lets a popup finish opening or closing (real transitions). */
async function settled() {
  await new Promise((resolve) => setTimeout(resolve, 400))
  await flushPromises()
}

function pressEscape() {
  const top = [...document.querySelectorAll('dialog[open], [role="dialog"]')].at(-1)
  if (top?.tagName === 'DIALOG') {
    top.dispatchEvent(new Event('cancel', { cancelable: true }))
    return
  }
  document.dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
  )
}

async function openEvent() {
  // Real transitions: a popup acts once it has opened (after-enter).
  const form = mount(EventDrawer, {
    attachTo: document.body,
    props: { person: record },
    global: { stubs: { transition: false } },
  })
  wrapper = form
  form.vm.open({ eventId: residence.id })
  await settled()
}

describe('a popup opened from a form', () => {
  it('closes on Esc and leaves the form open under it', async () => {
    await openEvent()
    buttonNamed('Add photos or scans').click()
    await settled()
    expect(popups()).toEqual(['Edit residence', 'Upload'])

    pressEscape()
    await settled()
    expect(popups()).toEqual(['Edit residence'])

    pressEscape()
    await settled()
    expect(popups()).toEqual([])
  })

  it('takes the focus as a delete confirmation, and Esc closes only it', async () => {
    await openEvent()
    buttonNamed('Delete').click()
    await settled()
    const confirmation = popups().at(-1)!
    expect(confirmation).toMatch(/^Delete residence/)
    const top = [
      ...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]'),
    ].at(-1)!
    expect(top.contains(document.activeElement)).toBe(true)

    pressEscape()
    await settled()
    expect(popups()).toEqual(['Edit residence'])
    expect(sent('DELETE', `/api/events/${residence.id}`)).toEqual([])
  })
})

describe('a long form on a phone', () => {
  const happy = () =>
    (window as unknown as { happyDOM: { setViewport: (size: object) => void } }).happyDOM

  it('keeps Save out of the part that scrolls, so it stays on screen', async () => {
    happy().setViewport({ width: 390, height: 844 })
    try {
      const names = Array.from({ length: 6 }, (_, index) =>
        personName({ position: index, given: `Name ${index + 1}` }),
      )
      wrapper = mount(EditPersonDrawer, {
        attachTo: document.body,
        props: { show: false, person: { ...record, names } as Person },
      })
      await wrapper.setProps({ show: true })
      await flushPromises()
      const save = buttonNamed('Save')
      const dialog = save.closest<HTMLElement>('dialog[open], [role="dialog"]')
      expect(dialog).not.toBeNull()
      // The form's body scrolls; Save sits in the popup's footer, outside it.
      const body = dialog!.querySelector<HTMLElement>('.ik-modal__body, .n-card-content')
      expect(body?.textContent).toContain('Name 6')
      expect(body!.contains(save)).toBe(false)
    } finally {
      happy().setViewport({ width: 1024, height: 768 })
    }
  })
})
