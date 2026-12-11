// Every link between pages of the built site reaches a page, and its #anchor a
// heading on it; every image of the site is in it (both example families'
// screenshots too). VitePress itself fails the build on a missing page only.
// Usage (after docs:build): node .vitepress/check-links.mjs [dist directory]
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'

const dist = process.argv[2] ?? new URL('./dist', import.meta.url).pathname

function htmlFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) return htmlFiles(path)
    return entry.name.endsWith('.html') ? [path] : []
  })
}

const unescape = (s) =>
  s.replaceAll('&amp;', '&').replaceAll('&quot;', '"').replaceAll('&#39;', "'").replaceAll('&lt;', '<').replaceAll('&gt;', '>')

const ids = new Map()
const links = []
const images = []
for (const file of htmlFiles(dist)) {
  const page = `/${relative(dist, file).split(sep).join('/')}`
  const html = readFileSync(file, 'utf8')
  ids.set(page, new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => unescape(m[1]))))
  for (const m of html.matchAll(/<a [^>]*href="([^"]+)"/g)) links.push([page, unescape(m[1])])
  for (const m of html.matchAll(/<img [^>]*src="(\/[^"]+)"/g)) images.push([page, unescape(m[1])])
}

// A link on the page itself, a root path or one relative to the page, as the
// browser resolves it; null for another site or scheme.
function pageOf(from, href) {
  if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith('//')) return null
  const url = new URL(href, `http://site${from}`)
  const path = url.pathname
  if (path.endsWith('.html')) return path
  return path.endsWith('/') ? `${path}index.html` : `${path}.html`
}

const broken = []
for (const [from, href] of links) {
  const [path, anchor] = href.split('#', 2)
  if (/\.(svg|webp|png|jpg|json|txt)$/.test(path)) continue
  const target = pageOf(from, path || from)
  if (target === null) continue
  if (!ids.has(target)) broken.push(`${from}: ${href} (no such page)`)
  else if (anchor && !ids.get(target).has(decodeURIComponent(anchor))) broken.push(`${from}: ${href} (no such anchor)`)
}
for (const [from, src] of images) {
  if (!existsSync(join(dist, decodeURIComponent(src.split(/[?#]/)[0])))) broken.push(`${from}: ${src} (no such image)`)
}
for (const line of broken) console.error(line)
console.log(`${links.length} links, ${images.length} images, ${broken.length} broken`)
process.exit(broken.length ? 1 : 0)
