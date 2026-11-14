import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it } from 'vitest'
import type { PersonSummary } from '../../src/api/contracts'
import PersonRow from '../../src/components/PersonRow.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// Misaka 18973: a profile opens in a new tab. The People list's rows are links: a click opens the
// profile in the app, Cmd/Ctrl+click and a middle click are the browser's (a new tab).

const person = { ...mykola.people[0], portrait_url: null } as unknown as PersonSummary

describe('a People row', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people', component: { template: '<div />' } },
        { path: '/people/:id', component: { template: '<div />' } },
      ],
    })
    await router.push('/people')
    wrapper = mount(PersonRow, {
      props: { person },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    return { router, link: wrapper.find('a').element as HTMLAnchorElement }
  }

  it('is a link to the profile, named by the person', async () => {
    const { link } = await open()
    expect(link.getAttribute('href')).toBe(`/people/${person.id}`)
    expect(link.getAttribute('aria-label')).toContain(person.display_name)
  })

  it('exposes a conflicting record indicator to assistive technology', async () => {
    await open()
    await wrapper!.setProps({ person: { ...person, conflict: true } })
    const indicator = document.querySelector('[aria-label="Conflicting records"]')!
    expect(indicator).not.toBeNull()
    expect(indicator.closest('[aria-hidden="true"]')).toBeNull()
  })

  it('opens the profile in the app on a click', async () => {
    const { router, link } = await open()
    link.click()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe(`/people/${person.id}`)
  })

  it('leaves a Ctrl+click to the browser', async () => {
    const { router, link } = await open()
    const event = new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true })
    link.dispatchEvent(event)
    await flushPromises()
    expect(event.defaultPrevented).toBe(false)
    expect(router.currentRoute.value.fullPath).toBe('/people')
  })
})
