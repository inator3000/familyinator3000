// The header of a person's page on a narrow card: a long name broke inside a word
// («Костянтинівн|а»), a double surname ran past the card's edge, and a line of places could
// start with a comma. A browser breaks a line only where the text lets it, which is what these
// cases look at.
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
import type { Person } from '../../src/api/contracts'
import PersonView from '../../src/views/people/PersonView.vue'
import { citation, personRecord, sourceRef } from '../support/proofFixtures'
import { signInAs } from '../support/signIn'
import { path } from '../support/sources'

const ID = '01a1556d-2276-7528-824d-ed9b3df1de3e'
let wrapper: ReturnType<typeof mount> | null = null

async function open(fields: Partial<Person>) {
  const record = personRecord({ id: ID, ...fields })
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) =>
    path(input) === `/people/${ID}`
      ? Response.json(record)
      : Response.json({ items: [], person: null }),
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/people/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<p />' } },
    ],
  })
  await router.push(`/people/${ID}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

beforeEach(() => {
  document.body.innerHTML = ''
  setActivePinia(createPinia())
  signInAs('owner')
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('the header of a person', () => {
  it('keeps only the last part of a double surname together with its mark', async () => {
    const name = 'Олександра Костянтинівна Задорожна-Ковальчук-Вишневецька'
    await open({
      display_name: name,
      surname: 'Задорожна-Ковальчук-Вишневецька',
      names: [
        {
          ...personRecord().names[0]!,
          display: name,
          given: 'Олександра',
          patronymic: 'Костянтинівна',
          surname: 'Задорожна-Ковальчук-Вишневецька',
          proof: 'unconfirmed',
        },
      ],
    })
    const heading = document.body.querySelector('h1')!
    expect(heading.textContent?.replace(/\s+/g, ' ').trim()).toContain(name)
    // What may not wrap is one word and the mark, not the whole surname.
    const together = heading.querySelector('.person-head__glue')!
    expect(together.textContent?.trim()).toBe('Вишневецька')
    expect(together.querySelector('.person-head__proof')).not.toBeNull()
  })

  it.each([
    [2, 'keeps two marks on the line of the last word'],
    [3, 'lets three marks wrap'],
  ])('with %i marks: %s, on the first name and the others', async (marks) => {
    const cited = {
      ...personRecord().names[0]!,
      // An unconfirmed name has a mark of its own: these are the citations' alone.
      proof: 'confirmed' as const,
      citations: Array.from({ length: marks }, (_, at) => citation(sourceRef(at + 1, 'Book'))),
    }
    await open({
      surname: 'Коваленко',
      names: [
        { ...cited, id: 'n1', display: 'Микола Коваленко', surname: 'Коваленко' },
        { ...cited, id: 'n2', display: 'Mykola Kovalenko', surname: 'Kovalenko' },
      ],
    })
    for (const line of ['h1', '.person-head__other']) {
      const name = document.body.querySelector(line)!
      expect(name.querySelector('.person-head__proof')?.children, line).toHaveLength(marks)
      expect(!!name.querySelector('.person-head__glue'), line).toBe(marks < 3)
    }
  })

  it('counts the mark of an unconfirmed name with its citations', async () => {
    await open({
      surname: 'Коваленко',
      names: [
        {
          ...personRecord().names[0]!,
          proof: 'unconfirmed',
          citations: [1, 2].map((number) => citation(sourceRef(number, 'Book'))),
        },
      ],
    })
    expect(document.body.querySelector('h1 .person-head__glue')).toBeNull()
  })

  it('has a space to break a line at between two places', async () => {
    const place = (id: string, name: string) => ({ id, name, full_name: name, type: 'settlement' })
    await open({
      places: [place('p1', 'Звягель'), place('p2', 'Сурамі, Хашурський муніципалітет')],
    } as unknown as Partial<Person>)
    const line = [...document.body.querySelectorAll('p')].find((one) =>
      one.textContent?.includes('Звягель'),
    )!
    // The arrow ends its line (a no-break space before it), the next place may start one.
    expect(line.textContent).toMatch(/Звягель\u00a0→\s+Сурамі, Хашурський/)
  })
})
