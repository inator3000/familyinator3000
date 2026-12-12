import { menuItem } from '@inator3000/ui-kit/v2'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// The "/" dialog's sources: the backend's people, places and sources through the
// app's own transport (session, workspace), then the app's pages. Only the
// network under the real API client is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import { searchSources } from '../../src/lib/globalSearch'

const answer = {
  query: 'Kovalenko',
  groups: [
    {
      key: 'people',
      label: 'People',
      hits: [
        {
          id: '019f71aa-0000-7000-8000-000000000001',
          title: 'Ostap Kovalenko',
          subtitle: '1921–1998, Lviv',
          url: '/people/019f71aa-0000-7000-8000-000000000001',
          icon: 'people',
          score: 0.6,
          meta: {},
        },
      ],
      total: 3,
      more_url: '/people?q=Kovalenko',
      notice: null,
      error: null,
    },
  ],
}

function sent(): URL[] {
  return mocks.fetcher.mock.calls.map(([input]) => {
    const url = input instanceof Request ? input.url : String(input)
    return new URL(url, 'https://family.example.test')
  })
}

const pages = [menuItem('People', '/people'), menuItem('Settings', '/settings')]

describe('global search sources', () => {
  beforeEach(() => {
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () => Response.json(answer))
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  it('asks GET /api/search and answers its groups with the list link', async () => {
    const [api] = searchSources(pages)
    const signal = new AbortController().signal

    const groups = await api!.search('Kovalenko', { signal, scope: null } as never)

    const [url, ...more] = sent()
    expect(more).toEqual([])
    expect(url?.pathname).toBe('/api/search')
    expect(url?.searchParams.get('q')).toBe('Kovalenko')
    expect(url?.searchParams.has('providers')).toBe(false)
    expect(groups).toEqual([
      expect.objectContaining({
        key: 'people',
        hits: answer.groups[0]!.hits,
        total: 3,
        moreUrl: '/people?q=Kovalenko',
      }),
    ])
  })

  it('narrows to one provider by its chip and offers the three as chips', async () => {
    const [api] = searchSources(pages)

    await api!.search('Lviv', { signal: new AbortController().signal, scope: 'places' } as never)

    expect(sent()[0]?.searchParams.get('providers')).toBe('places')
    expect(api!.scopes.map((scope) => scope.key)).toEqual(['people', 'places', 'sources'])
  })

  it("finds the app's pages without the network", async () => {
    const [, nav] = searchSources(pages)

    const groups = await nav!.search('sett', {
      signal: new AbortController().signal,
      scope: null,
    } as never)

    expect(groups.flatMap((group) => group.hits.map((hit) => hit.url))).toEqual(['/settings'])
    expect(mocks.fetcher).not.toHaveBeenCalled()
  })
})
