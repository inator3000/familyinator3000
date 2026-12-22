// In happy-dom `navigator.locks` is null. A browser has them on https and on localhost, and the
// ui-kit's API client then sends a sign-in at once; without them it first waits its turn
// among the tabs through localStorage (plain http on a LAN). This lock is the page's own.
const tails = new Map<string, Promise<unknown>>()

const locks = {
  request<T>(name: string, work: () => Promise<T>): Promise<T> {
    const result = (tails.get(name) ?? Promise.resolve()).then(work)
    tails.set(
      name,
      result.catch(() => undefined),
    )
    return result
  },
}

if (typeof navigator !== 'undefined' && !navigator.locks) {
  Object.defineProperty(navigator, 'locks', { value: locks, configurable: true })
}
