// A notification's link names its archive (`?workspace=<id>`): it opens there,
// whichever archive the tab was in, and the address keeps only the page.
import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { installWorkspaceLinks } from '../../src/lib/workspaceLinks'

const A = '019f71aa-0000-7000-8000-0000000000aa'
const B = '019f71aa-0000-7000-8000-0000000000bb'

async function opened(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/people/:id', '/timeline'].map((one) => ({
      path: one,
      component: { template: '<p />' },
    })),
  })
  const setActiveWorkspace = vi.fn()
  installWorkspaceLinks(router, () => ({
    user: { workspaces: [{ id: A }, { id: B }] },
    setActiveWorkspace,
  }))
  await router.push('/')
  await router.push(path)
  // The query-only replace runs after the navigation it follows.
  await new Promise((done) => setTimeout(done, 0))
  return { setActiveWorkspace, address: router.currentRoute.value.fullPath }
}

describe('a link to another archive', () => {
  it('switches to the archive it names and leaves only the page in the address', async () => {
    const { setActiveWorkspace, address } = await opened(`/people/x?workspace=${B}`)

    expect(setActiveWorkspace).toHaveBeenCalledWith(B)
    expect(address).toBe('/people/x')
  })

  it('keeps the rest of the query', async () => {
    const { address } = await opened(
      `/timeline?scope=everyone&upcoming=14&close=true&workspace=${A}`,
    )

    expect(address).toBe('/timeline?scope=everyone&upcoming=14&close=true')
  })

  it('only drops the query for an archive the account is not in', async () => {
    const { setActiveWorkspace, address } = await opened(
      '/people/x?workspace=019f71aa-0000-7000-8000-0000000000cc',
    )

    expect(setActiveWorkspace).not.toHaveBeenCalled()
    expect(address).toBe('/people/x')
  })
})
