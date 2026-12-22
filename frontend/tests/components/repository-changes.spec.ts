// A repository is one record for all its sources: corrected from the picker in a source's form,
// it reads so on the page under the form too, though the form itself is closed without a save.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import SourcesView from '../../src/views/sources/SourcesView.vue'
import SourceView from '../../src/views/sources/SourceView.vue'
import { signInAs } from '../support/signIn'
import { DAPO, path, repositories, S1, sourceS1 } from '../support/sources'

/** The server's repository, which the PATCH changes and every source is answered with. */
let dapo = repositories[1]!
let writes: string[] = []
let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  document.body.innerHTML = ''
  dapo = repositories[1]!
  writes = []
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const route = path(input)
    const method = init?.method ?? 'GET'
    if (method !== 'GET') writes.push(`${method} ${route}`)
    if (route === `/repositories/${DAPO}` && method === 'PATCH') {
      dapo = { ...dapo, ...JSON.parse(String(init?.body)) }
      return Response.json(dapo)
    }
    const source = sourceS1({
      repository: { id: DAPO, name: dapo.name, short_name: dapo.short_name },
    })
    if (route === '/repositories') return Response.json({ items: [repositories[0], dapo] })
    if (route === `/sources/${S1}`) return Response.json(source)
    if (route === '/sources')
      return Response.json({ items: [source], total: 1, has_more: false, next_cursor: null })
    return Response.json({ items: [] })
  })
  setActivePinia(createPinia())
  signInAs('owner')
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function visit(address: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sources', component: SourcesView },
      { path: '/sources/:id', component: SourceView },
      { path: '/:p(.*)*', component: { template: '<p />' } },
    ],
  })
  await router.push(address)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}
/** The last one drawn: a form's own button, not the page's under it. */
async function press(label: string) {
  const found = [...document.body.querySelectorAll<HTMLElement>('button, [role="option"]')]
    .filter((one) => !one.closest('dialog:not([open])'))
    .filter((one) => (one.getAttribute('aria-label') ?? one.textContent?.trim()) === label)
    .at(-1)
  if (!found) throw new Error(`no ${label}`)
  found.click()
  await flushPromises()
}
const field = (label: string) =>
  document.body.querySelector<HTMLInputElement>(`dialog[open] [aria-label="${label}"]`)!
async function rename(shortName: string) {
  const box = field('Short name of the repository')
  box.value = shortName
  box.dispatchEvent(new Event('input'))
  await flushPromises()
}
/** What the page itself says, without the forms over it. */
function page(): string {
  const copy = document.body.querySelector('main')!.cloneNode(true) as HTMLElement
  for (const dialog of copy.querySelectorAll('dialog')) dialog.remove()
  return copy.textContent!
}

describe('a repository corrected from a source’s form', () => {
  it('reads so on the source’s page once the form is closed', async () => {
    await visit(`/sources/${S1}`)
    expect(page()).toContain('DAPO')
    await press('Edit')
    await press('Edit repository')
    await rename('DAPOL')
    await press('Save repository')
    await press('Cancel')

    expect(page()).toContain('DAPOL')
  })

  it('reads so in the list of sources too', async () => {
    await visit('/sources')
    expect(page()).toContain('DAPO')
    await press('Add source')
    ;[...document.body.querySelectorAll<HTMLElement>('dialog[open] [role="radio"]')]
      .find((one) => one.textContent?.trim() === 'Existing')!
      .click()
    await flushPromises()
    const box = document.body.querySelector<HTMLInputElement>(
      'dialog[open] input[aria-label="Choose a repository"], dialog[open] input[role="combobox"]',
    )!
    box.value = 'DAPO'
    box.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await press('State Archive of Poltava Oblast · DAPO')
    await press('Edit repository')
    await rename('DAPOL')
    await press('Save repository')
    await press('Cancel')
    // A repository was picked for the new source: closing asks.
    await press('Discard')

    expect(page()).toContain('DAPOL')
  })

  it('is saved alone by Enter: the source’s form under it is not', async () => {
    await visit(`/sources/${S1}`)
    await press('Edit')
    const title = field('Source title')
    title.value = 'A title still being typed'
    title.dispatchEvent(new Event('input'))
    await flushPromises()
    await press('Edit repository')
    await rename('DAPOL')
    field('Short name of the repository').form!.dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true }),
    )
    await flushPromises()

    expect(writes).toEqual([`PATCH /repositories/${DAPO}`])
  })
})
