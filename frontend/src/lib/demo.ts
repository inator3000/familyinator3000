import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { DemoInfo } from '../api/contracts'

// A public demo (FAMILY_DEMO=1 on the server, docs/administration/public-demo.md). The
// server refuses uploads, the shared account's own settings and every
// notice that would leave it; the app only says so before anyone tries.
// Off (and nothing shown) until GET /demo says on.
export const demo = ref<DemoInfo | null>(null)
export const isDemo = computed(() => demo.value?.enabled === true)

// The words beside each control the demo turns off.
export const DEMO_UPLOADS_OFF = 'Uploads are off in the demo.'
export const DEMO_WORKSPACES_OFF = "Workspaces can't be renamed in the demo: everyone shares them."
export const DEMO_ACCOUNT_OFF =
  "The demo's account is shared: its password, email, picture and sign-ins can't be changed."

// The shared account takes no sign-in while the reset loads the seed (about
// a minute each time; until the next reset after a load that failed).
export const DEMO_RESETTING = 'The demo is being reset; try again in a minute.'

let loading: Promise<void> | null = null

/** Reads GET /demo once; an instance that cannot answer is not a demo. */
export function loadDemo(): Promise<void> {
  loading ??= api
    .demo()
    .then((info) => {
      demo.value = info
    })
    .catch(() => {
      demo.value = null
    })
  return loading
}

/** The next reset after `now`: every `minutes` from midnight UTC, as the server counts. */
export function nextReset(now: Date, minutes: number): Date {
  const step = minutes * 60_000
  const midnight = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())
  return new Date(midnight + (Math.floor((now.getTime() - midnight) / step) + 1) * step)
}

const clock = (at: Date) => at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

function every(minutes: number, hour: string): string {
  if (minutes === 60) return hour
  return minutes % 60 === 0 ? `every ${minutes / 60} hours` : `every ${minutes} minutes`
}

/** "Demo · resets hourly · next at 15:00": the line above the account (AppScaffold `#notice`). */
export function demoNoticeText(
  info: DemoInfo,
  now: Date,
  timeOf: (at: Date) => string = clock,
): string {
  const minutes = info.reset_minutes ?? 60
  return `Demo · resets ${every(minutes, 'hourly')} · next at ${timeOf(nextReset(now, minutes))}`
}

/** "Demo — data resets every hour; don't enter anything private. Next reset at 15:00." */
export function demoBannerText(
  info: DemoInfo,
  now: Date,
  timeOf: (at: Date) => string = clock,
): string {
  const minutes = info.reset_minutes ?? 60
  return `Demo — data resets ${every(minutes, 'every hour')}; don't enter anything private. Next reset at ${timeOf(nextReset(now, minutes))}.`
}
