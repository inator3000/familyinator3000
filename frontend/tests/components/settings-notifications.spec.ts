// Settings → Notifications: the Close family of every archive the account is
// in: one Remind ahead for all of them (saves at once), then each archive with
// how many are in your own Close family there and a link that opens People in
// that archive filtered by it (an empty one says nothing is sent from it);
// then the kit's events table and the time of the day's notices with
// Familyinator's words.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

const mocks = vi.hoisted(() => ({
  transport: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  closeFamilyNotices: vi.fn(),
  setCloseFamilyNotices: vi.fn(),
}))
vi.mock('../../src/api/client', async (original) => {
  const real = await original<typeof import('../../src/api/client')>()
  return {
    ...real,
    transport: mocks.transport,
    api: {
      ...real.api,
      closeFamilyNotices: mocks.closeFamilyNotices,
      setCloseFamilyNotices: mocks.setCloseFamilyNotices,
    },
  }
})

import { installWorkspaceLinks } from '../../src/lib/workspaceLinks'
import NotificationSettings from '../../src/views/settings/NotificationSettings.vue'

let wrapper: VueWrapper | null = null
let saved = 0
const KOVALENKO = '0193a5d2-0000-7000-8000-00000000000a'
const HRYTSENKO = '0193a5d2-0000-7000-8000-00000000000b'
const archives = [
  { workspace_id: KOVALENKO, name: 'Kovalenko family', total: 2 },
  { workspace_id: HRYTSENKO, name: 'Hrytsenko archive', total: 0 },
]
const switchedTo: string[] = []

function prefs() {
  return {
    events: [
      {
        key: 'dates.birthday',
        label: 'Birthdays',
        description: '',
        channels: { inbox: true, push: false },
      },
      {
        key: 'dates.digest',
        label: 'Daily digest',
        description: '',
        channels: { inbox: false, push: true },
      },
    ],
    channels: [
      { key: 'inbox', label: 'In app', available: true },
      { key: 'push', label: 'Push', available: true },
    ],
    quiet_hours: { from: null, to: null, time_zone: 'Europe/Kyiv' },
    daily: { send_at: '09:00:00', time_zone: 'Europe/Kyiv' },
  }
}

beforeEach(() => {
  saved = 0
  switchedTo.length = 0
  mocks.transport.get.mockImplementation(async (path: string) =>
    path === '/push/devices' ? [] : prefs(),
  )
  mocks.transport.put.mockImplementation(async () => prefs())
  mocks.closeFamilyNotices.mockImplementation(async () => ({ remind_ahead: saved, archives }))
  mocks.setCloseFamilyNotices.mockImplementation(async (days: number) => {
    saved = days
    return { remind_ahead: days, archives }
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.restoreAllMocks()
})

let router: ReturnType<typeof createRouter>

async function open() {
  router = createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/people', '/settings/preferences'].map((path) => ({
      path,
      component: { template: '<p />' },
    })),
  })
  // The app's ?workspace= links (router.ts), with an account in both archives.
  installWorkspaceLinks(router, () => ({
    user: { workspaces: archives.map((one) => ({ id: one.workspace_id })) },
    setActiveWorkspace: (id) => switchedTo.push(id),
  }))
  await router.push('/')
  wrapper = mount(NotificationSettings, {
    attachTo: document.body,
    global: { plugins: [router] },
  })
  await flushPromises()
  return wrapper
}

const text = () => document.body.textContent ?? ''
const ahead = () => document.body.querySelector<HTMLSelectElement>('#close-family-remind-ahead')
const peopleLinks = () =>
  [...document.body.querySelectorAll<HTMLAnchorElement>('a[href]')].filter(
    (link) => link.textContent?.trim() === 'Open on People',
  )
// The archive's row: the settings row holding its name.
const row = (name: string) =>
  [...document.body.querySelectorAll<HTMLElement>('*')]
    .filter((el) => el.textContent?.includes(name) && el.querySelector('a[href]'))
    .at(-1)

it('shows one Remind ahead and every archive with its own Close family count', async () => {
  await open()

  expect(text()).toContain('in every archive you are in')
  expect(document.body.querySelectorAll('#close-family-remind-ahead')).toHaveLength(1)
  const select = ahead()
  expect(select?.options[select.selectedIndex]?.textContent?.trim()).toBe('Off')
  expect(row('Kovalenko family')?.textContent).toContain('2 people in your close family.')
  expect(row('Hrytsenko archive')?.textContent).toContain('Nobody yet — nothing is sent from it.')
  expect(peopleLinks()).toHaveLength(2)
})

it('saves Remind ahead as soon as it is picked', async () => {
  await open()
  const select = ahead()
  const three = [...(select?.options ?? [])].find(
    (one) => one.textContent?.trim() === '3 days before',
  )
  if (!select || !three) throw new Error('no Remind ahead of 3 days')
  select.value = three.value
  select.dispatchEvent(new Event('change', { bubbles: true }))
  await flushPromises()

  expect(mocks.setCloseFamilyNotices).toHaveBeenCalledTimes(1)
  expect(mocks.setCloseFamilyNotices).toHaveBeenCalledWith(3)
  wrapper?.unmount()
  await open()
  expect(ahead()?.options[ahead()!.selectedIndex]?.textContent?.trim()).toBe('3 days before')
})

it('opens People filtered by the Close family in the archive of the row', async () => {
  await open()
  const link = row('Hrytsenko archive')?.querySelector<HTMLAnchorElement>('a[href]')
  if (!link) throw new Error('no Open on People for Hrytsenko archive')
  link.click()
  await flushPromises()

  expect(switchedTo).toEqual([HRYTSENKO])
  expect(router.currentRoute.value.fullPath).toBe('/people?close=true')
})

it('lists the date events and the time of the day’s notices with Family’s words', async () => {
  await open()

  expect(mocks.transport.get).toHaveBeenCalledWith('/notifications/preferences')
  expect(text()).toContain('Birthdays')
  expect(text()).toContain('Daily digest')
  expect(text()).toContain("Time of the day's notices")
  expect(text()).toContain(
    'Birthdays and anniversaries of your close family, and the digest, come at this time.',
  )
})
