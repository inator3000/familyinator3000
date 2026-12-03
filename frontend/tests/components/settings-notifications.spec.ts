// Settings → Notifications: the open archive's Close family (how many, a link
// to People filtered by it, and Remind ahead, which saves at once), a hint and
// the same link when the list is empty, then the kit's events table and the
// time of the day's notices with Familyinator's words.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

const mocks = vi.hoisted(() => ({
  transport: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  closeFamily: vi.fn(),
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
      closeFamily: mocks.closeFamily,
      closeFamilyNotices: mocks.closeFamilyNotices,
      setCloseFamilyNotices: mocks.setCloseFamilyNotices,
    },
  }
})

import NotificationSettings from '../../src/views/settings/NotificationSettings.vue'

let wrapper: VueWrapper | null = null
let saved = 0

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
  mocks.transport.get.mockImplementation(async (path: string) =>
    path === '/push/devices' ? [] : prefs(),
  )
  mocks.transport.put.mockImplementation(async () => prefs())
  mocks.closeFamily.mockResolvedValue({ items: [], total: 2 })
  mocks.closeFamilyNotices.mockImplementation(async () => ({ remind_ahead: saved }))
  mocks.setCloseFamilyNotices.mockImplementation(async (days: number) => {
    saved = days
    return { remind_ahead: days }
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.restoreAllMocks()
})

async function open() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/people', '/settings/preferences'].map((path) => ({
      path,
      component: { template: '<p />' },
    })),
  })
  await router.push('/')
  wrapper = mount(NotificationSettings, {
    props: { archive: 'Kovalenko family' },
    attachTo: document.body,
    global: { plugins: [router] },
  })
  await flushPromises()
  return wrapper
}

const text = () => document.body.textContent ?? ''
const ahead = () => document.body.querySelector<HTMLSelectElement>('#close-family-remind-ahead')
const peopleLink = () =>
  [...document.body.querySelectorAll<HTMLAnchorElement>('a[href]')].find(
    (link) => link.textContent?.trim() === 'Open on People',
  )

it('shows the Close family with its count, a link to it on People and Remind ahead', async () => {
  await open()

  expect(text()).toContain('Close family')
  expect(text()).toContain('Their birthdays and anniversaries in Kovalenko family')
  expect(peopleLink()?.getAttribute('href')).toBe('/people?close=true')
  const select = ahead()
  expect(select?.options[select.selectedIndex]?.textContent?.trim()).toBe('Off')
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

  expect(mocks.setCloseFamilyNotices).toHaveBeenCalledWith(3)
  wrapper?.unmount()
  await open()
  expect(ahead()?.options[ahead()!.selectedIndex]?.textContent?.trim()).toBe('3 days before')
})

it('says nothing is sent while the Close family is empty, and links to People', async () => {
  mocks.closeFamily.mockResolvedValue({ items: [], total: 0 })
  await open()

  expect(text()).toContain(
    'Nobody is in your close family in Kovalenko family yet, so nothing is sent from it.',
  )
  expect(peopleLink()?.getAttribute('href')).toBe('/people?close=true')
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
