import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { ComboBox, Modal as ModalCard } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { SourceRecord } from '../../src/api/contracts'
import SourceDrawer from '../../src/components/SourceDrawer.vue'
import { DAPO, path, repositories, requests, S1, sourceS1 } from '../support/sources'
import { pressOutside } from '../support/modal'

let sourceReply: () => Response | Promise<Response>

function sent(method: string, route: string): Request[] {
  return requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )
}

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function input(label: string): HTMLInputElement {
  const found = document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)
  if (!found) throw new Error(`no ${label} field`)
  return found
}

async function type(label: string, value: string) {
  const field = input(label)
  field.value = value
  field.dispatchEvent(new Event('input'))
  await flushPromises()
}

function mode(label: string) {
  const found = [...document.body.querySelectorAll<HTMLElement>('[role="radio"], label')].find(
    (item) => item.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} option`)
  found.click()
  return flushPromises()
}

/** The text of the form field around an input. */
function fieldText(label: string): string {
  return input(label).closest('label, fieldset')?.textContent ?? ''
}

const created = sourceS1({ shows: [], citations: 0, people: 0 })

describe('Source sheet', () => {
  let wrapper: ReturnType<typeof mount<typeof SourceDrawer>> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    sourceReply = () => Response.json(created, { status: 201 })
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const route = path(input)
      if (route === '/repositories') return Response.json({ items: repositories })
      if (route.startsWith('/sources')) return sourceReply()
      return Response.json({})
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  const sheetOpen = () => wrapper!.findComponent(ModalCard).props('show')

  async function open(source: SourceRecord | null = null) {
    if (!wrapper) {
      wrapper = mount(SourceDrawer, {
        attachTo: document.body,
        props: {
          show: false,
          source,
          'onUpdate:show': (value: boolean) => wrapper!.setProps({ show: value }),
        },
      })
    } else {
      await wrapper.setProps({ show: false, source })
    }
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  it('loads repositories only when opened and refreshes them on reopening', async () => {
    wrapper = mount(SourceDrawer, {
      attachTo: document.body,
      props: {
        show: false,
        'onUpdate:show': (value: boolean) => wrapper!.setProps({ show: value }),
      },
    })
    await flushPromises()
    expect(sent('GET', '/repositories')).toHaveLength(0)
    await open()
    expect(sent('GET', '/repositories')).toHaveLength(1)
    button('Cancel').click()
    await flushPromises()
    expect(sheetOpen()).toBe(false)
    expect(sent('GET', '/repositories')).toHaveLength(1)
    await open()
    expect(sent('GET', '/repositories')).toHaveLength(2)
  })

  it('makes a new repository with the source', async () => {
    await open()
    await type('Source title', '  Metric book, 1921 ')
    await mode('New repository')
    await type('Repository name', 'State Archive of Poltava Oblast')
    await type('Repository short name', 'DAPO')
    button('Add source').click()
    await flushPromises()

    expect(await sent('POST', '/sources')[0]!.json()).toMatchObject({
      title: 'Metric book, 1921',
      repository_id: null,
      repository: { name: 'State Archive of Poltava Oblast', short_name: 'DAPO' },
    })
    expect(wrapper!.emitted('saved')).toEqual([[created]])
    expect(sheetOpen()).toBe(false)
  })

  it('files the source under an existing repository by its id', async () => {
    await open()
    await type('Source title', 'Census 1897')
    await mode('Existing')
    wrapper!.findComponent(ComboBox).vm.$emit('update:modelValue', DAPO)
    await flushPromises()
    button('Add source').click()
    await flushPromises()

    expect(await sent('POST', '/sources')[0]!.json()).toMatchObject({
      title: 'Census 1897',
      repository_id: DAPO,
      repository: null,
    })
  })

  it('asks for a title and a new repository’s name before sending', async () => {
    await open()
    await mode('New repository')
    button('Add source').click()
    await flushPromises()

    expect(sent('POST', '/sources')).toHaveLength(0)
    expect(fieldText('Source title')).toContain('Give the source a title')
    expect(fieldText('Repository name')).toContain('Name the repository')
  })

  it('shows the server’s message on the field it names and keeps the sheet open', async () => {
    sourceReply = () =>
      Response.json(
        {
          detail: [
            {
              loc: ['body', 'repository', 'name'],
              msg: 'String should have at most 300 characters',
            },
          ],
        },
        { status: 422 },
      )
    await open()
    await type('Source title', 'Census 1897')
    await mode('New repository')
    await type('Repository name', 'An archive')
    button('Add source').click()
    await flushPromises()

    expect(fieldText('Repository name')).toContain('String should have at most 300 characters')
    expect(document.body.textContent).not.toContain('The source could not be saved')
    expect(sheetOpen()).toBe(true)
  })

  it('sends one request when the form is submitted twice while saving', async () => {
    let answer: (response: Response) => void = () => {}
    sourceReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('Source title', 'Census 1897')
    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    button('Add source').click()
    await flushPromises()
    answer(Response.json(created, { status: 201 }))
    await flushPromises()

    expect(sent('POST', '/sources')).toHaveLength(1)
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('cannot be dismissed while saving', async () => {
    let answer: (response: Response) => void = () => {}
    sourceReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('Source title', 'Census 1897')
    button('Add source').click()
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
    expect(sheetOpen()).toBe(true)
    answer(Response.json(created, { status: 201 }))
    await flushPromises()
  })

  it('leaves a sheet reopened during a save alone when the earlier 422 lands', async () => {
    let answer: (response: Response) => void = () => {}
    sourceReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('Source title', 'Census 1897')
    button('Add source').click()
    await flushPromises()
    await open()
    await type('Source title', 'Letter from Olha')
    answer(
      Response.json({ detail: [{ loc: ['body', 'title'], msg: 'Too long' }] }, { status: 422 }),
    )
    await flushPromises()

    expect(document.body.textContent).not.toContain('Too long')
    expect(input('Source title').value).toBe('Letter from Olha')
    expect(sheetOpen()).toBe(true)
  })

  it('does not close a reopened sheet when the earlier save succeeds', async () => {
    let answer: (response: Response) => void = () => {}
    sourceReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open()
    await type('Source title', 'Census 1897')
    button('Add source').click()
    await flushPromises()
    await open()
    await type('Source title', 'Letter from Olha')
    answer(Response.json(created, { status: 201 }))
    await flushPromises()

    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(sheetOpen()).toBe(true)
    expect(input('Source title').value).toBe('Letter from Olha')
  })

  it('sends only what changed when editing', async () => {
    sourceReply = () => Response.json(sourceS1())
    await open(sourceS1())
    expect(input('Source title').value).toBe(sourceS1().title)
    await type('Call number', 'f. 1011, op. 1, spr. 2134')
    await type('Source date', '1921–1922')
    button('Save source').click()
    await flushPromises()

    expect(await sent('PATCH', `/sources/${S1}`)[0]!.json()).toEqual({
      call_number: 'f. 1011, op. 1, spr. 2134',
      date: { text: '1921–1922' },
    })
  })

  it('detaches the repository when editing to None', async () => {
    sourceReply = () => Response.json(sourceS1({ repository: null }))
    await open(sourceS1())
    await mode('None')
    button('Save source').click()
    await flushPromises()

    expect(await sent('PATCH', `/sources/${S1}`)[0]!.json()).toEqual({ repository_id: null })
  })

  it('closes without a request when nothing changed', async () => {
    await open(sourceS1())
    button('Save source').click()
    await flushPromises()

    expect(sent('PATCH', `/sources/${S1}`)).toHaveLength(0)
    expect(sheetOpen()).toBe(false)
  })
})
