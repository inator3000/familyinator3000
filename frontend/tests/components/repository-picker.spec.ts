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
import RepositoryDialog from '../../src/components/RepositoryDialog.vue'
import RepositoryPicker from '../../src/components/RepositoryPicker.vue'
import type { RepositoryChoice } from '../../src/lib/sources'
import { DAPO, path, repositories } from '../support/sources'

describe('Repository picker', () => {
  let wrapper: ReturnType<typeof mount<typeof RepositoryPicker>> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      path(input) === '/repositories' ? Response.json({ items: repositories }) : Response.json({}),
    )
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function mountPicker(value: RepositoryChoice, problems: Record<string, string> = {}) {
    wrapper = mount(RepositoryPicker, {
      attachTo: document.body,
      props: {
        modelValue: value,
        problems,
        'onUpdate:modelValue': (next: RepositoryChoice) => wrapper!.setProps({ modelValue: next }),
      },
    })
    await flushPromises()
  }

  const choice = () => wrapper!.props('modelValue')
  function mode(label: string): HTMLElement {
    const found = [...document.body.querySelectorAll<HTMLElement>('[role="radio"], label')].find(
      (item) => item.textContent?.trim() === label,
    )
    if (!found) throw new Error(`no ${label} option`)
    return found
  }

  it('is a group, so its mode buttons are not named after one label', async () => {
    await mountPicker({ mode: 'none' })

    const group = document.body.querySelector('fieldset')
    expect(group?.querySelector('legend')?.textContent).toContain('Repository')
    expect(group?.textContent).toContain('New repository')
  })

  it('picks an existing repository from the workspace, named with its short name', async () => {
    await mountPicker({ mode: 'none' })
    mode('Existing').click()
    await flushPromises()
    expect(choice()).toEqual({ mode: 'existing', id: '' })

    const input = document.querySelector<HTMLInputElement>('input[role="combobox"]')!
    input.value = 'DAPO'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    const options = [...document.querySelectorAll<HTMLElement>('[role="option"]')]
    expect(options.map((option) => option.textContent?.trim())).toEqual([
      'State Archive of Poltava Oblast · DAPO',
    ])
    options[0]!.click()
    await flushPromises()

    expect(choice()).toEqual({ mode: 'existing', id: DAPO })
  })

  it('takes a new repository inline and keeps what was typed when switching back', async () => {
    await mountPicker({ mode: 'none' })
    mode('New repository').click()
    await flushPromises()
    const name = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Repository name"]',
    )!
    name.value = 'State Archive of Poltava Oblast'
    name.dispatchEvent(new Event('input'))
    const short = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Repository short name"]',
    )!
    short.value = 'DAPO'
    short.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(choice()).toEqual({
      mode: 'new',
      name: 'State Archive of Poltava Oblast',
      short_name: 'DAPO',
    })

    mode('None').click()
    await flushPromises()
    expect(choice()).toEqual({ mode: 'none' })
    mode('New repository').click()
    await flushPromises()

    expect(choice()).toEqual({
      mode: 'new',
      name: 'State Archive of Poltava Oblast',
      short_name: 'DAPO',
    })
  })

  it('shows the server’s message on the new repository’s name', async () => {
    await mountPicker(
      { mode: 'new', name: ' ', short_name: '' },
      { 'repository.name': 'String should have at least 1 character' },
    )

    const name = document.body.querySelector('input[aria-label="Repository name"]')!
    expect(name.closest('label, fieldset, .ik-field')?.textContent ?? '').toContain(
      'String should have at least 1 character',
    )
  })

  const field = (label: string) =>
    document.body.querySelector<HTMLInputElement | HTMLTextAreaElement>(
      `dialog[open] [aria-label="${label}"]`,
    )!
  function button(label: string): HTMLButtonElement {
    const found = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (item) =>
        !item.closest('dialog:not([open])') &&
        (item.getAttribute('aria-label') ?? item.textContent?.trim()) === label,
    )
    if (!found) throw new Error(`no ${label} button`)
    return found
  }
  async function press(label: string) {
    button(label).click()
    await flushPromises()
  }
  const sentTo = (method: string) =>
    mocks.fetcher.mock.calls
      .map(([input, init]) => ({ route: path(input), init }))
      .filter((one) => one.route === `/repositories/${DAPO}` && one.init?.method === method)

  // A typo in an archive's name stayed for ever, and an imported one's address, link and note
  // were shown nowhere.
  it('corrects the picked repository, sending only what changed', async () => {
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (path(input) === '/repositories')
        return Response.json({
          items: repositories.map((one) =>
            one.id === DAPO ? { ...one, address: 'Poltava', url: 'https://poltava.example' } : one,
          ),
        })
      return Response.json({ ...repositories[1], ...JSON.parse(String(init?.body ?? '{}')) })
    })
    await mountPicker({ mode: 'existing', id: DAPO })
    await press('Edit repository')
    expect(document.body.textContent).toContain('3 sources kept here')
    expect(field('Address of the repository').value).toBe('Poltava')
    expect(field('Link of the repository').value).toBe('https://poltava.example')

    const name = field('Name of the repository')
    name.value = 'State Archive of Poltava Region'
    name.dispatchEvent(new Event('input'))
    await flushPromises()
    await press('Save repository')

    expect(sentTo('PATCH').map((one) => JSON.parse(String(one.init?.body)))).toEqual([
      { name: 'State Archive of Poltava Region' },
    ])
    // Its transition never ends in happy-dom: the dialog is told to close.
    expect(wrapper!.findComponent(RepositoryDialog).props('show')).toBe(false)
    const box = document.querySelector<HTMLInputElement>('input[role="combobox"]')!
    expect(box.value || box.closest('div')?.textContent).toContain('Poltava Region')
    expect(choice()).toEqual({ mode: 'existing', id: DAPO })
    expect(wrapper!.emitted('changed')).toHaveLength(1)
  })

  it('keeps what was typed when the server refuses it, with the reason at the field', async () => {
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      path(input) === '/repositories'
        ? Response.json({ items: repositories })
        : Response.json(
            { detail: [{ loc: ['body', 'url'], msg: 'Not a link', type: 'value_error' }] },
            { status: 422 },
          ),
    )
    await mountPicker({ mode: 'existing', id: DAPO })
    await press('Edit repository')
    const link = field('Link of the repository')
    link.value = 'poltava'
    link.dispatchEvent(new Event('input'))
    await flushPromises()
    await press('Save repository')

    expect(document.body.querySelector('dialog[open]')?.textContent).toContain('Not a link')
    expect(field('Link of the repository').value).toBe('poltava')
  })

  it('deletes it after saying what stays, and the source has none then', async () => {
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      path(input) === '/repositories'
        ? Response.json({ items: repositories })
        : Response.json({ ok: true, sources_detached: 3 }),
    )
    await mountPicker({ mode: 'existing', id: DAPO })
    await press('Edit repository')
    await press('Delete')
    expect(document.body.textContent).toContain(
      'Its 3 sources stay, with their call numbers, and have no repository.',
    )
    expect(sentTo('DELETE')).toHaveLength(0)
    await press('Delete repository')

    expect(sentTo('DELETE')).toHaveLength(1)
    expect(choice()).toEqual({ mode: 'none' })
    mode('Existing').click()
    await flushPromises()
    expect(choice()).toEqual({ mode: 'existing', id: '' })
  })
})
