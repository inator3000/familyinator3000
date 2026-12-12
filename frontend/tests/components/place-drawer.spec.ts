import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { Modal as ModalCard } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { PlaceRecord } from '../../src/api/contracts'
import PlaceDrawer from '../../src/components/PlaceDrawer.vue'
import { MYRHOROD_RAION, placeRows, SOROCHYNTSI, sorochyntsi } from '../support/placesUi'
import { path, requests } from '../support/sources'
import { pressOutside } from '../support/modal'

let writeReply: () => Response | Promise<Response>

function sent(method: string, route: string): Request[] {
  return requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )
}

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function input(label: string): HTMLInputElement {
  const found = document.body.querySelector<HTMLInputElement>(
    `input[aria-label="${label}"], textarea[aria-label="${label}"]`,
  )
  if (!found) throw new Error(`no ${label} field`)
  return found
}

async function type(label: string, value: string) {
  const field = input(label)
  field.value = value
  field.dispatchEvent(new Event('input'))
  await flushPromises()
}

/** The text of the form field around a control. */
function fieldText(control: Element): string {
  return control.closest('label, fieldset')?.textContent ?? ''
}

function row(prefix: string): HTMLElement | null {
  return document.body.querySelector<HTMLElement>(`[aria-label^="${prefix}"]`)
}

const pending = () => {
  let answer: (response: Response) => void = () => {}
  writeReply = () => new Promise<Response>((resolve) => (answer = resolve))
  return (response: Response) => answer(response)
}

const problem = (path: string, message: string, code = 'date.invalid') =>
  Response.json({ detail: { code, message, params: { path } } }, { status: 422 })

describe('Place sheet', () => {
  let wrapper: ReturnType<typeof mount<typeof PlaceDrawer>> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    writeReply = () => Response.json(sorochyntsi(), { status: 201 })
    mocks.fetcher.mockImplementation(async (request: unknown, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      if (path(request) === '/places' && method === 'GET')
        return Response.json({ items: placeRows, total: 3, has_more: false, next_cursor: null })
      if (path(request).startsWith('/places')) return writeReply()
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

  async function open(place: PlaceRecord | null = null) {
    if (!wrapper) {
      wrapper = mount(PlaceDrawer, {
        attachTo: document.body,
        props: {
          show: false,
          place,
          'onUpdate:show': (value: boolean) => wrapper!.setProps({ show: value }),
        },
      })
    } else {
      await wrapper.setProps({ show: false, place })
    }
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  it('composes each row’s range and the picked jurisdiction into the request', async () => {
    await open()
    await type('Name 1', ' Sorochintsy ')
    await type('Name 1 language', 'ru')
    await type('Name 1 in use until', '1919')
    button('Add name').click()
    await flushPromises()
    await type('Name 2', 'Velyki Sorochyntsi')
    await type('Name 2 in use from', '1919')
    button('Add jurisdiction').click()
    await flushPromises()
    row('Myrhorod raion, Poltava oblast')!.click()
    await flushPromises()
    await type('Jurisdiction 1 from', '1923')
    await type('Jurisdiction 1 until', '1937')
    await type('Latitude', '49,98')
    await type('Longitude', '33.62')
    button('Add place').click()
    await flushPromises()

    expect(await sent('POST', '/places')[0]!.json()).toEqual({
      type: 'settlement',
      names: [
        { name: 'Sorochintsy', lang: 'ru', valid: { text: 'TO 1919' } },
        { name: 'Velyki Sorochyntsi', lang: null, valid: { text: 'FROM 1919' } },
      ],
      parents: [{ parent_id: MYRHOROD_RAION, valid: { text: 'FROM 1923 TO 1937' } }],
      latitude: 49.98,
      longitude: 33.62,
      note: null,
    })
    expect(sheetOpen()).toBe(false)
  })

  it('reads stored ranges back and sends an edited one composed, the rest as recorded', async () => {
    writeReply = () => Response.json(sorochyntsi())
    await open(sorochyntsi())
    expect(input('Name 1').value).toBe('Sorochintsy')
    expect(input('Name 1 in use from').value).toBe('')
    expect(input('Name 1 in use until').value).toBe('1919')
    expect(input('Name 2 in use from').value).toBe('1919')
    expect(input('Jurisdiction 1 until').value).toBe('1923')
    expect(input('Jurisdiction 2 from').value).toBe('1923')
    expect(input('Latitude').value).toBe('49.9833')

    await type('Name 1 in use from', '1880')
    button('Save place').click()
    await flushPromises()

    const patch = await sent('PATCH', `/places/${SOROCHYNTSI}`)[0]!.json()
    expect(Object.keys(patch)).toEqual(['names'])
    expect(patch.names[0]).toEqual({
      name: 'Sorochintsy',
      lang: 'ru',
      valid: { text: 'FROM 1880 TO 1919' },
    })
    expect(patch.names[1].valid).toMatchObject({ qualifier: 'from', start: { year: 1919 } })
  })

  it('moves a name up and sends the new order', async () => {
    writeReply = () => Response.json(sorochyntsi())
    await open(sorochyntsi())
    button('Move name 2 up').click()
    await flushPromises()
    button('Save place').click()
    await flushPromises()

    const patch = await sent('PATCH', `/places/${SOROCHYNTSI}`)[0]!.json()
    expect(patch.names.map((item: { name: string }) => item.name)).toEqual([
      'Velyki Sorochyntsi',
      'Sorochintsy',
    ])
  })

  it('folds a removed name and jurisdiction with Undo, and Save leaves them out', async () => {
    writeReply = () => Response.json(sorochyntsi())
    await open(sorochyntsi())
    button('Remove name 1').click()
    button('Remove jurisdiction 1').click()
    button('Remove jurisdiction 2').click()
    await flushPromises()
    expect(row('Sorochintsy')!.textContent).toContain('will be removed')
    expect(row('Jurisdiction 1')!.textContent).toContain('will be removed')
    // The name left wins now: it is Name 1, nothing goes above it, and it has no ×.
    expect(input('Name 1').value).toBe('Velyki Sorochyntsi')
    expect(button('Move name 1 up').disabled).toBe(true)
    expect(button('Move name 1 down').disabled).toBe(true)
    expect(
      [...document.body.querySelectorAll('button')].some((b) =>
        b.getAttribute('aria-label')?.startsWith('Remove name'),
      ),
    ).toBe(false)
    const undo = [...row('Jurisdiction 2')!.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === 'Undo',
    )!
    undo.click()
    await flushPromises()
    expect(input('Jurisdiction 2 from').value).toBe('1923')
    button('Save place').click()
    await flushPromises()

    const patch = await sent('PATCH', `/places/${SOROCHYNTSI}`)[0]!.json()
    expect(Object.keys(patch).sort()).toEqual(['names', 'parents'])
    expect(patch.names.map((item: { name: string }) => item.name)).toEqual(['Velyki Sorochyntsi'])
    expect(patch.parents.map((item: { parent_id: string }) => item.parent_id)).toEqual([
      MYRHOROD_RAION,
    ])
  })

  it('moves a place name past a folded one', async () => {
    writeReply = () => Response.json(sorochyntsi())
    await open(sorochyntsi())
    button('Add name').click()
    await flushPromises()
    await type('Name 3', 'Sorochynci')
    button('Remove name 2').click()
    await flushPromises()
    button('Move name 2 up').click()
    await flushPromises()
    expect(input('Name 1').value).toBe('Sorochynci')
    // And back down past it with ↓.
    button('Move name 1 down').click()
    await flushPromises()
    expect(input('Name 1').value).toBe('Sorochintsy')
    button('Move name 1 down').click()
    await flushPromises()
    button('Save place').click()
    await flushPromises()

    const patch = await sent('PATCH', `/places/${SOROCHYNTSI}`)[0]!.json()
    expect(patch.names.map((item: { name: string }) => item.name)).toEqual([
      'Sorochynci',
      'Sorochintsy',
    ])
  })

  it('adds a place without a folded name, even an empty one', async () => {
    writeReply = () => Response.json(sorochyntsi(), { status: 201 })
    await open()
    await type('Name 1', 'Sorochintsy')
    button('Add name').click()
    await flushPromises()
    // Left empty, the new name would stop Save with «Give the name».
    button('Remove name 2').click()
    await flushPromises()
    button('Add place').click()
    await flushPromises()

    const body = await sent('POST', '/places')[0]!.json()
    expect(body.names).toEqual([{ name: 'Sorochintsy', lang: null }])
  })

  it('closes without a request when nothing changed', async () => {
    await open(sorochyntsi())
    button('Save place').click()
    await flushPromises()

    expect(sent('PATCH', `/places/${SOROCHYNTSI}`)).toHaveLength(0)
    expect(sheetOpen()).toBe(false)
  })

  it('shows a name’s range problem on that row, and keeps it there when the row moves', async () => {
    writeReply = () => problem('names[1].valid', "Unknown month 'Mai'")
    await open(sorochyntsi())
    await type('Name 2 in use from', 'Mai 1919')
    button('Save place').click()
    await flushPromises()

    expect(fieldText(input('Name 2 in use from'))).toContain("Unknown month 'Mai'")
    expect(fieldText(input('Name 1 in use from'))).not.toContain("Unknown month 'Mai'")
    expect(document.body.textContent).not.toContain('The place could not be saved')
    expect(sheetOpen()).toBe(true)

    button('Move name 2 up').click()
    await flushPromises()
    expect(fieldText(input('Name 1 in use from'))).toContain("Unknown month 'Mai'")
  })

  it('shows a cycle on the jurisdiction and a coordinate range on its field', async () => {
    writeReply = () =>
      problem('parents[0].parent_id', 'A place cannot lie inside itself', 'place.cycle')
    await open(sorochyntsi())
    await type('Jurisdiction 1 until', '1924')
    button('Save place').click()
    await flushPromises()
    expect(fieldText(button('Change jurisdiction 1'))).toContain('A place cannot lie inside itself')
    expect(fieldText(button('Change jurisdiction 2'))).not.toContain('inside itself')

    writeReply = () =>
      Response.json(
        {
          detail: [{ loc: ['body', 'latitude'], msg: 'Input should be less than or equal to 90' }],
        },
        { status: 422 },
      )
    await type('Latitude', '149.98')
    button('Save place').click()
    await flushPromises()
    expect(fieldText(input('Latitude'))).toContain('Input should be less than or equal to 90')
  })

  it('asks for both coordinates or neither before sending', async () => {
    await open()
    await type('Name 1', 'Lubny')
    await type('Latitude', '50.02')
    button('Add place').click()
    await flushPromises()

    expect(sent('POST', '/places')).toHaveLength(0)
    expect(fieldText(input('Longitude'))).toContain('Give both latitude and longitude, or neither')
  })

  it('describes both coordinate inputs by the rule under the pair', async () => {
    await open()
    for (const label of ['Latitude', 'Longitude']) {
      const ids = input(label).getAttribute('aria-describedby')?.split(/\s+/) ?? []
      const said = ids.map((id) => document.getElementById(id)?.textContent?.trim() ?? '')
      expect(said, label).toContain('Both or neither')
    }
  })

  it('never offers the place itself as its own jurisdiction', async () => {
    await open(sorochyntsi())
    button('Add jurisdiction').click()
    await flushPromises()

    const offered = [
      ...document.body.querySelectorAll<HTMLElement>(
        'fieldset [aria-label$=", Settlement"], fieldset [aria-label$=", District"]',
      ),
    ].map((item) => item.getAttribute('aria-label'))
    expect(offered).toContain('Poltava, Poltava oblast, Settlement')
    expect(offered.some((label) => label?.startsWith('Velyki Sorochyntsi'))).toBe(false)
  })

  it('sends one request when the form is submitted twice while saving', async () => {
    const answer = pending()
    await open()
    await type('Name 1', 'Lubny')
    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    button('Add place').click()
    await flushPromises()
    answer(Response.json(sorochyntsi(), { status: 201 }))
    await flushPromises()

    expect(sent('POST', '/places')).toHaveLength(1)
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('cannot be dismissed while saving', async () => {
    const answer = pending()
    await open()
    await type('Name 1', 'Lubny')
    button('Add place').click()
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
    answer(Response.json(sorochyntsi(), { status: 201 }))
    await flushPromises()
  })

  it('leaves a sheet reopened during a save alone when the earlier 422 lands', async () => {
    const answer = pending()
    await open()
    await type('Name 1', 'Lubny')
    button('Add place').click()
    await flushPromises()
    await open()
    await type('Name 1', 'Myrhorod')
    answer(problem('names', 'Too long'))
    await flushPromises()

    expect(document.body.textContent).not.toContain('Too long')
    expect(input('Name 1').value).toBe('Myrhorod')
    expect(sheetOpen()).toBe(true)
  })

  it('does not close a reopened sheet when the earlier save succeeds', async () => {
    const answer = pending()
    await open()
    await type('Name 1', 'Lubny')
    button('Add place').click()
    await flushPromises()
    await open()
    await type('Name 1', 'Myrhorod')
    answer(Response.json(sorochyntsi(), { status: 201 }))
    await flushPromises()

    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(sheetOpen()).toBe(true)
    expect(input('Name 1').value).toBe('Myrhorod')
  })
})
