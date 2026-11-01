import type { Upcoming, UpcomingPage } from '../../src/api/contracts'

const TYPE_OF: Record<string, string> = {
  birthday: 'birth',
  birth: 'birth',
  anniversary: 'marriage',
  death: 'death',
}

/** GET /upcoming over `items` (the whole range, in the server's order): narrowed to the
 *  `types` asked for, a page of them when the query asks (`limit`, `cursor`). */
export function upcomingPage(
  today: string,
  items: readonly unknown[],
  query: URLSearchParams,
  offTypes: UpcomingPage['off_types'] = [],
): UpcomingPage {
  const types = query.getAll('types')
  const all = (items as Upcoming[]).filter(
    (item) => !types.length || types.includes(TYPE_OF[item.kind]!),
  )
  const start = Number(query.get('cursor') ?? 0)
  const end = start + Number(query.get('limit') ?? all.length)
  return {
    today,
    days: Number(query.get('days') ?? 14),
    items: all.slice(start, end),
    has_more: end < all.length,
    next_cursor: end < all.length ? String(end) : null,
    total: all.length,
    off_types: offTypes,
  }
}
