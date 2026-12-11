// The browser half of shoot.sh: signs in to a local demo and writes PNGs.
//
//   node shoot.mjs <base-url> <out-dir> <set|signin> [name,name...]
//
// <set> is one of SETS below: every screenshot of the docs from that family's archive.
// `signin` shoots the demo's sign-in page (the server runs with FAMILY_DEMO=1 for it).
// Names (`desktop-tree`, `phone-person`...) limit the run to those shots.
import { chromium } from 'playwright'

const [, , base, outDir, setName, onlyArg] = process.argv
const only = onlyArg ? new Set(onlyArg.split(',')) : null

// Each family's archive and the people some shots open. `skip`: shots of a feature the
// family does not have; the docs show those from the other family whatever the switch says.
export const SETS = {
  roosevelt: {
    archive: 'Roosevelt family',
    mother: 'Anna Rebecca Hall',
    grandfather: 'Theodore Roosevelt Sr.',
    skip: ['desktop-name-forms', 'desktop-place'],
  },
  kosach: {
    archive: 'Косачі й Драгоманови',
    mother: 'Ольга Петрівна Драгоманова',
    grandfather: 'Петро Акимович Драгоманов',
    skip: [],
  },
}

const DESKTOP = { width: 1280, height: 800, mobile: false }
const PHONE = { width: 412, height: 915, mobile: true }
const done = []
const failed = []

async function open(size) {
  const browser = await chromium.launch()
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height },
    isMobile: size.mobile,
    hasTouch: size.mobile,
    deviceScaleFactor: 1,
    colorScheme: 'dark',
    locale: 'en-GB',
    timezoneId: 'UTC',
  })
  return { browser, page: await context.newPage() }
}

async function signIn(page) {
  let token = null
  page.on('response', async (response) => {
    if (/\/api\/auth\/(login|refresh)/.test(response.url()) && response.status() === 200) {
      token = (await response.json().catch(() => ({}))).access_token ?? token
    }
  })
  await page.goto(`${base}/login`)
  await page.waitForSelector('form input')
  const inputs = page.locator('form input')
  await inputs.nth(0).fill('demo')
  await inputs.nth(1).fill('familyinator3000')
  await page.locator('form button[type="submit"]').click()
  await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 20000 })
  await page.waitForTimeout(1000)
  return async (path, workspace, init = {}) => {
    const response = await fetch(`${base}${path}`, {
      ...init,
      headers: {
        authorization: `Bearer ${token}`,
        origin: base,
        'content-type': 'application/json',
        ...(workspace ? { 'x-workspace-id': workspace } : {}),
      },
    })
    if (!response.ok) throw new Error(`${path}: ${response.status}`)
    return response.status === 204 ? null : response.json()
  }
}

function shooter(page, size, skip) {
  const prefix = size.mobile ? 'phone' : 'desktop'
  return async (name, steps) => {
    const key = `${prefix}-${name}`
    if (skip.includes(key) || (only && !only.has(key))) return
    try {
      await steps()
      await page.waitForTimeout(1200)
      await page.mouse.move(size.width - 2, size.height - 2)
      await page.screenshot({ path: `${outDir}/${key}.png` })
      done.push(key)
    } catch (error) {
      failed.push(`${key}: ${String(error.message).split('\n')[0].slice(0, 200)}`)
    }
    await page.keyboard.press('Escape').catch(() => {})
    await page.keyboard.press('Escape').catch(() => {})
  }
}

async function shootSet(set, size) {
  const { browser, page } = await open(size)
  const api = await signIn(page)
  const me = await api('/api/auth/me')
  const W = me.workspaces.find((one) => one.name === set.archive)?.id
  if (!W) throw new Error(`no archive named ${set.archive}`)
  const everyone = []
  for (let cursor = null; ; ) {
    const found = await api(
      `/api/people?limit=100${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
      W,
    )
    everyone.push(...found.items)
    if (!found.has_more) break
    cursor = found.next_cursor
  }
  const named = (name) => {
    const person = everyone.find((one) => one.display_name === name)
    if (!person) throw new Error(`no ${name} in ${set.archive}`)
    return person
  }
  const homeId = (await api('/api/me/home-person', W)).person.id
  const home = await api(`/api/people/${homeId}`, W)
  const mother = named(set.mother)
  const grandfather = named(set.grandfather)

  const go = async (path, settle = 2200) => {
    const join = path.includes('?') ? '&' : '?'
    await page.goto(`${base}${path}${join}workspace=${W}`)
    await page.waitForLoadState('networkidle').catch(() => {})
    await page.waitForTimeout(settle)
  }
  const card = (id) => page.locator(`button.fam-node[data-person="${id}"]`).first()
  const shot = shooter(page, size, set.skip ?? [])

  await shot('dashboard', () => go('/'))
  await shot('person', () => go(`/people/${homeId}`, 3000))
  await shot('tree', () => go('/tree', 3500))
  if (size.mobile) {
    await browser.close()
    return
  }
  await shot('people', () => go('/people'))
  await shot('person-relatives', async () => {
    await go(`/people/${homeId}`, 3000)
    await page.mouse.move(640, 500)
    await page.mouse.wheel(0, 700)
  })
  await shot('person-edit', async () => {
    await go(`/people/${homeId}`, 3000)
    await page.locator('button[aria-label="Edit"]').first().click()
  })
  await shot('tree-path', async () => {
    await go('/tree', 3500)
    await card(grandfather.id).click({ force: true })
    await page.waitForTimeout(1200)
    await page.locator('.fam-panel__kin[aria-pressed]').first().click()
  })
  await shot('tree-centre', async () => {
    await go('/tree', 3500)
    await card(mother.id).click({ force: true })
    await page.waitForTimeout(1000)
    await page.getByText('Centre here', { exact: true }).first().click()
    await page.waitForTimeout(2000)
  })
  await shot('tree-view', async () => {
    await go('/tree', 3500)
    await page.getByRole('button', { name: 'View', exact: true }).first().click()
  })
  await shot('tree-export', async () => {
    await go('/tree', 3500)
    await page.locator('button[aria-label="Export image"]').first().click()
  })
  await shot('tree-research', async () => {
    await go('/tree', 3500)
    await page.locator('button[aria-label="Research & edit"]').first().click()
    await page.waitForTimeout(800)
    await card(homeId).click({ force: true })
  })
  await shot('timeline', () => go('/timeline', 3000))
  await shot('upcoming', () => go('/timeline?scope=everyone&upcoming=365', 3000))
  await shot('place', () => go(`/places/${home.birth.place.id}`, 2500))
  await shot('places', () => go('/places', 2500))
  await shot('map', () => go('/map', 4500))
  await shot('sources', () => go('/sources'))
  const source = (home.sources ?? [])[0]
  await shot('source', () => go(`/sources/${source?.id ?? source?.source?.id ?? source?.source_id}`))
  const birth = (home.events ?? []).find((one) => one.type === 'birth') ?? (home.events ?? [])[0]
  await shot('event', () => go(`/events/${birth?.id}`))
  await shot('photos', () => go('/photos', 3000))
  await shot('viewer', async () => {
    await go('/photos', 3000)
    await page.locator('.media-tile, [class*="tile"] img').first().click()
    await page.waitForTimeout(1500)
  })
  await shot('settings-archive', () => go('/settings/archive'))
  await shot('name-forms', async () => {
    await go('/settings/archive')
    await page.getByRole('button', { name: /name forms/i }).first().click()
  })
  await shot('research-settings', async () => {
    await go('/settings/archive')
    await page.getByRole('button', { name: /research suggestions/i }).first().click()
  })
  await shot('export', async () => {
    await go('/settings/archive')
    await page.getByRole('button', { name: /export/i }).first().click()
  })
  await shot('notifications', () => go('/settings/notifications'))
  await shot('members', () => go('/settings/members'))
  await shot('users', () => go('/settings/users'))
  await shot('registration', () => go('/settings/registration'))
  await shot('tokens', () => go('/settings/tokens'))
  await shot('import', () => go('/people?import=1'))
  await browser.close()
}

async function shootSignIn() {
  const { browser, page } = await open(DESKTOP)
  const shot = shooter(page, DESKTOP, [])
  await shot('signin-demo', async () => {
    await page.goto(`${base}/login`)
    await page.waitForSelector('form input')
  })
  await browser.close()
}

if (setName === 'signin') {
  await shootSignIn()
} else {
  const set = SETS[setName]
  if (!set) throw new Error(`unknown set ${setName}: ${Object.keys(SETS).join(', ')} or signin`)
  await shootSet(set, DESKTOP)
  await shootSet(set, PHONE)
}
console.log(`${setName}: ${done.length} shot`)
if (failed.length) {
  console.error(`${setName}: ${failed.length} failed\n${failed.join('\n')}`)
  process.exit(1)
}
