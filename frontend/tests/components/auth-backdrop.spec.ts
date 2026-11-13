import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { NMessageProvider } from 'naive-ui'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

// Misaka 2026-10-25 (19711 «login backgroud», 19720 «Давай C»): the sign-in
// and create-account pages draw a faint family archive behind the card:
// framed portraits, oval cameos, letters and wedding rings. It is decoration,
// so assistive tech skips it.
globalThis.fetch = async () => new Response('{}', { status: 404 })

import LoginView from '../../src/views/auth/LoginView.vue'
import RegisterView from '../../src/views/auth/RegisterView.vue'

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => setActivePinia(createPinia()))
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

async function open(path: string): Promise<void> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/login', component: LoginView },
      { path: '/register', component: RegisterView },
    ],
  })
  await router.push(path)
  wrapper = mount(
    { render: () => h(NMessageProvider, null, () => h(RouterView)) },
    { attachTo: document.body, global: { plugins: [router] } },
  )
  await flushPromises()
}

describe('auth page backdrop', () => {
  for (const path of ['/login', '/register']) {
    it(`${path} draws the family archive behind the card, hidden from assistive tech`, async () => {
      await open(path)
      expect(document.body.textContent).toContain(
        path === '/login' ? 'Your family tree is waiting.' : 'Start your family tree.',
      )
      const art = document.body.querySelector('[data-testid="family-backdrop"]')
      expect(art).not.toBeNull()
      expect(art?.closest('[aria-hidden="true"]')).not.toBeNull()
      const glyphs = [...(art?.querySelectorAll('svg path') ?? [])].map((path) =>
        path.getAttribute('d'),
      )
      // portrait, cameo, letter and rings all appear
      expect(new Set(glyphs).size).toBe(4)
      expect(art?.closest('form')).toBeNull()
    })
  }
})
