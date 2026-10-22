/**
 * The browser's part of the tree export (#44): text measured in the app's fonts, the screen's
 * colours resolved, the portraits fetched and embedded, the PNG rasterised and the download.
 * The picture itself is built by the pure `treeExport.ts`.
 */
import type { Tree } from '../api/contracts'
import { type ExportPalette, type Measure, pngScale } from './treeExport'
import { FAMILY_SIDES } from './treeSides'
import { images } from './media'

/** Latin and Cyrillic: `document.fonts.load` loads only the faces whose `unicode-range` covers
 * its sample text, and ui-kit's Inter is one face per script. */
const FACE_SAMPLE = 'Aa Ґїєі'

/** Text widths from a canvas in the page's loaded fonts, so a cut name ends where it would. */
export async function canvasMeasure(fontFamily: string): Promise<Measure> {
  const context = document.createElement('canvas').getContext('2d')
  await document.fonts?.ready
  // Load the faces the cards use before measuring with them, Cyrillic too: an export made
  // before any Cyrillic was painted would otherwise measure names in the fallback font.
  await Promise.all(
    ['400', '500', '600'].map((weight) =>
      document.fonts?.load(`${weight} 12px ${fontFamily}`, FACE_SAMPLE).catch(() => undefined),
    ),
  )
  const cache = new Map<string, number>()
  return (text, font) => {
    const key = `${font}\n${text}`
    let width = cache.get(key)
    if (width === undefined) {
      if (context) {
        context.font = font
        width = context.measureText(text).width
      } else width = text.length * 7
      cache.set(key, width)
    }
    return width
  }
}

/** A CSS colour (a variable, `color-mix`, any syntax) as plain `rgb()` / `rgba()`, which every
 * SVG viewer reads. */
function plainColour(css: string, probe: HTMLElement, pixel: CanvasRenderingContext2D): string {
  probe.style.color = css
  pixel.clearRect(0, 0, 1, 1)
  pixel.fillStyle = getComputedStyle(probe).color
  pixel.fillRect(0, 0, 1, 1)
  const [r, g, b, a] = pixel.getImageData(0, 0, 1, 1).data
  return a === 255
    ? `rgb(${r},${g},${b})`
    : `rgba(${r},${g},${b},${Math.round((a! / 255) * 100) / 100})`
}

/** "As on screen": the theme's colours, resolved from its CSS variables. */
export function screenPalette(): ExportPalette {
  const probe = document.createElement('span')
  probe.style.display = 'none'
  document.body.append(probe)
  const pixel = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  try {
    const css = (name: string) => plainColour(`var(${name})`, probe, pixel)
    const sides = Object.fromEntries(
      FAMILY_SIDES.map((side) => [side, css(`--fam-side-${side}`)]),
    ) as ExportPalette['sides']
    return {
      background: css('--color-surface-0'),
      card: css('--color-surface-2'),
      border: css('--color-border-strong'),
      text: css('--color-text-strong'),
      muted: css('--color-text-muted'),
      dim: css('--color-text-dim'),
      wire: css('--color-border-strong'),
      label: css('--color-surface-1'),
      accent: css('--color-brand'),
      sides,
    }
  } finally {
    probe.remove()
  }
}

/** A portrait downscaled to `px` square (2× its drawn size) as a JPEG data URI. */
async function portraitUri(url: string, px: number): Promise<string | null> {
  try {
    const bitmap = await createImageBitmap(await images.blob(url))
    const canvas = document.createElement('canvas')
    canvas.width = px
    canvas.height = px
    const context = canvas.getContext('2d')
    if (!context) return null
    // Cover: the middle square of a portrait that is not square.
    const side = Math.min(bitmap.width, bitmap.height)
    context.drawImage(
      bitmap,
      (bitmap.width - side) / 2,
      (bitmap.height - side) / 2,
      side,
      side,
      0,
      0,
      px,
      px,
    )
    bitmap.close()
    return canvas.toDataURL('image/jpeg', 0.86)
  } catch {
    // A portrait that does not load is drawn as the placeholder.
    return null
  }
}

/** The drawn people's portraits as data URIs, a few requests at a time. */
export async function portraitUris(
  tree: Tree,
  drawn: Iterable<string>,
  size: number,
): Promise<Map<string, string>> {
  const urls = new Map(tree.people.map((person) => [person.id, person.portrait_url]))
  const queue = [...new Set(drawn)].filter((id) => urls.get(id))
  const found = new Map<string, string>()
  const worker = async () => {
    for (let id = queue.shift(); id; id = queue.shift()) {
      const uri = await portraitUri(urls.get(id)!, size * 2)
      if (uri) found.set(id, uri)
    }
  }
  await Promise.all(Array.from({ length: 6 }, worker))
  return found
}

const toBase64 = (buffer: ArrayBuffer) => {
  const bytes = new Uint8Array(buffer)
  let binary = ''
  for (let i = 0; i < bytes.length; i += 0x8000)
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(binary)
}

/** Every `@font-face` of the page's `family` (ui-kit's Inter is a Latin and a Cyrillic face,
 * each with its `unicode-range`) with the font inline: an SVG drawn as an image cannot load the
 * page's fonts, and the cards were measured in them. A face that cannot be read is left out,
 * and its text falls back. */
export async function inlineFontFaces(family: string): Promise<string> {
  const faces: string[] = []
  for (const sheet of Array.from(document.styleSheets)) {
    let rules: CSSRuleList
    try {
      rules = sheet.cssRules
    } catch {
      continue
    }
    for (const rule of Array.from(rules)) {
      if (!(rule instanceof CSSFontFaceRule)) continue
      if (rule.style.getPropertyValue('font-family').replace(/["']/g, '').trim() !== family)
        continue
      const src = /url\(["']?([^"')]+)["']?\)/.exec(rule.style.getPropertyValue('src'))?.[1]
      if (!src) continue
      try {
        const url = new URL(src, sheet.href ?? document.baseURI)
        const response = await fetch(url)
        if (!response.ok) continue
        const data = toBase64(await response.arrayBuffer())
        const weight = rule.style.getPropertyValue('font-weight') || '100 900'
        const range = rule.style.getPropertyValue('unicode-range')
        faces.push(
          `@font-face{font-family:${family};font-weight:${weight};${range ? `unicode-range:${range};` : ''}src:url(data:font/woff2;base64,${data}) format("woff2")}`,
        )
      } catch {
        // Left out, as above.
      }
    }
  }
  return faces.join('')
}

/** The SVG rasterised at up to 2× (`pngScale`), with the page's fonts inline. */
export async function svgToPng(svg: string, width: number, height: number): Promise<Blob> {
  const face = await inlineFontFaces('Inter')
  const source = face ? svg.replace(/(<svg[^>]*>)/, `$1<style>${face}</style>`) : svg
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml' }))
  try {
    const image = new Image()
    image.decoding = 'sync'
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve()
      image.onerror = () => reject(new Error('The picture could not be drawn'))
      image.src = url
    })
    await image.decode().catch(() => undefined)
    const scale = pngScale(width, height)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(width * scale)
    canvas.height = Math.round(height * scale)
    const context = canvas.getContext('2d')
    if (!context) throw new Error('The picture is too large to draw here')
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (blob) =>
          blob ? resolve(blob) : reject(new Error('The picture is too large to draw here')),
        'image/png',
      ),
    )
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Save a file through the browser's download. */
export function download(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.style.display = 'none'
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
