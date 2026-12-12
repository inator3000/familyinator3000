import { flushPromises, mount } from '@vue/test-utils'
import { installModalRoutes, modalRoute, PageRouterView } from '@inator3000/ui-kit/v2'
import { defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import AppSettings from '../../src/views/settings/AppSettings.vue'

/**
 * Family's Settings dialog open on `/settings/<section>` over a page, as the
 * app wires it: the kit's modal route with the page under it.
 */
export async function openSettings(section = '') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<p>page</p>' } },
      { path: '/login', component: { template: '<p>sign in</p>' } },
      modalRoute('/settings/:rest(.*)*', { fallback: '/' }),
    ],
  })
  installModalRoutes(router)
  await router.push(section ? `/settings/${section}` : '/settings')
  const frame = defineComponent({ render: () => [h(PageRouterView), h(AppSettings)] })
  const wrapper = mount(frame, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

/** The topmost open dialog over the Settings dialog: a page's own dialog. */
export function overSettings(): HTMLElement | null {
  const open = [
    ...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]'),
  ].filter((one) => !one.classList.contains('ik-settings-dialog'))
  return open.at(-1) ?? null
}
