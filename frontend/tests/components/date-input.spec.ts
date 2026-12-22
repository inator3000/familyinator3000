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
import type { DateRead, DateValue } from '../../src/api/contracts'
import DateInput from '../../src/components/DateInput.vue'

const DATE = '14 May 1921, 07.07.2012, c. 1921, 1921'
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** Preview answers the test releases one by one, keyed by the text sent. */
let answers: Map<string, (response: Response) => void>

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

async function type(placeholder: string, value: string) {
  const input = document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
  if (!input) throw new Error(`no ${placeholder} field`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

const stored = (date: Partial<DateRead>): DateRead => ({
  qualifier: 'exact',
  calendar: 'gregorian',
  start: null,
  end: null,
  phrase: null,
  display: '',
  gedcom: '',
  earliest: null,
  latest: null,
  sort_key: null,
  ...date,
})

describe('Date input', () => {
  let wrapper: ReturnType<typeof mount<typeof DateInput>> | null = null
  let value: DateValue | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    answers = new Map()
    mocks.fetcher.mockImplementation(
      async (_input: unknown, init?: RequestInit) =>
        new Promise<Response>((resolve) => {
          const body = JSON.parse(String(init?.body ?? '{}')) as DateValue
          answers.set(body.text ?? '', resolve)
        }),
    )
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  function render(initial: DateRead | null = null) {
    value = null
    wrapper = mount(DateInput, {
      attachTo: document.body,
      props: {
        initial,
        modelValue: null,
        'onUpdate:modelValue': (next: DateValue | null) => {
          value = next
        },
      },
    })
  }

  async function release(text: string, response: Response) {
    const answer = answers.get(text)
    if (!answer) throw new Error(`no preview asked for ${text}`)
    answer(response)
    await flushPromises()
  }

  it('shows the newest text’s preview when answers arrive out of order', async () => {
    render()
    await type(DATE, '1921')
    await wait(350)
    await type(DATE, '1923')
    await wait(350)
    await release('1923', Response.json({ display: '1923' }))
    await release('1921', Response.json({ display: '1921' }))

    expect(document.body.textContent).toContain('Reads as 1923')
    expect(document.body.textContent).not.toContain('Reads as 1921')
  })

  it('hides a preview as soon as the text changes', async () => {
    render()
    await type(DATE, '1921')
    await wait(350)
    await release('1921', Response.json({ display: '1921' }))
    expect(document.body.textContent).toContain('Reads as 1921')

    await type(DATE, '1923')
    expect(document.body.textContent).not.toContain('Reads as')
  })

  it('shows the parser’s message on the date field', async () => {
    render()
    await type(DATE, '14 Mai 1921')
    await wait(350)
    await release(
      '14 Mai 1921',
      Response.json(
        { detail: [{ loc: ['body'], msg: "Value error, start.month: Unknown month 'Mai'" }] },
        { status: 422 },
      ),
    )

    const group = document.body.querySelector('fieldset')!
    expect(group.textContent).toContain("Unknown month 'Mai'")
  })

  it('composes a Julian range for the API', async () => {
    render()
    button('Between').click()
    await flushPromises()
    await type('1880', '1880')
    await type('1885', '1885')
    document.body.querySelector<HTMLElement>('[role="switch"]')!.click()
    await flushPromises()

    expect(value).toEqual({ text: 'BET @#DJULIAN@ 1880 AND @#DJULIAN@ 1885' })
  })

  it('keeps a stored calculated date, its calendar and its phrase', async () => {
    render(
      stored({
        qualifier: 'calculated',
        calendar: 'julian',
        start: { year: 1894, month: 2, day: 21 },
        phrase: 'from the age at death',
      }),
    )
    await flushPromises()

    expect(button('Calculated').getAttribute('aria-checked')).toBe('true')
    expect(value).toEqual({ text: 'CAL @#DJULIAN@ 21 Feb 1894', phrase: 'from the age at death' })
  })

  it('fills in a stored year before 100 with its zeros, so it is not read as a day', async () => {
    render(stored({ start: { year: 12, month: 12, day: null }, display: 'Dec 12' }))
    await flushPromises()
    expect(value).toEqual({ text: 'Dec 0012' })
  })
})
