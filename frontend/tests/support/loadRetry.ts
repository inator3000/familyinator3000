import { flushPromises } from '@vue/test-utils'
import { expect, type Mock } from 'vitest'
import { path } from './sources'

/**
 * The next request to `route` fails as `fetch` does without a network; every
 * other request, and that one asked again, answers as the spec set it up.
 */
export function failOnce(fetcher: Mock, route: string): void {
  const reply = fetcher.getMockImplementation()!
  let failed = false
  fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    if (!failed && path(input) === route) {
      failed = true
      throw new TypeError('Failed to fetch')
    }
    return reply(input, init)
  })
}

/** How many requests went to `route`. */
export function requestsTo(fetcher: Mock, route: string): number {
  return fetcher.mock.calls.filter(([input]) => path(input) === route).length
}

/**
 * The page says it could not reach the server, in the kit's words, not the
 * browser's; «Try again» loads it again and the failure goes.
 */
export async function tryAgain(): Promise<void> {
  const alert = document.body.querySelector('[role="alert"]')
  expect(alert?.textContent).toContain(
    'Couldn’t reach the service. Check the connection and try again.',
  )
  expect(document.body.textContent).not.toContain('Failed to fetch')
  const retry = [...document.body.querySelectorAll('button')].find(
    (button) => button.textContent?.trim() === 'Try again',
  )
  expect(retry, '«Try again»').toBeTruthy()
  retry!.click()
  await flushPromises()
  expect(document.body.textContent).not.toContain('Couldn’t reach the service')
}
