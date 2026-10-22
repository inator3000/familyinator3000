import { afterEach, describe, expect, it, vi } from 'vitest'
import { canvasMeasure, inlineFontFaces } from '../../src/lib/treeExportFiles'

// The PNG export draws an SVG as an image, which cannot load the page's fonts: it carries
// them inline. ui-kit's Inter is two faces, Latin and Cyrillic, split by `unicode-range`.
// With only the first face inline, every Cyrillic name in the PNG was drawn in a fallback
// font, and cut where Inter would not cut it.
const KIT_FACES = [
  '@font-face{font-family:Inter;font-weight:100 900;src:url(/assets/Inter-Variable-a1.woff2)format("woff2-variations"),url(/assets/Inter-Variable-a1.woff2)format("woff2");unicode-range:U+20-7F,U+A0-FF}',
  '@font-face{font-family:Inter;font-weight:100 900;src:url(/assets/Inter-Variable-Cyrillic-b2.woff2)format("woff2-variations"),url(/assets/Inter-Variable-Cyrillic-b2.woff2)format("woff2");unicode-range:U+400-45F,U+490-491}',
  '@font-face{font-family:\'JetBrains Mono\';font-weight:100 800;src:url(/assets/JetBrainsMono-c3.woff2)format("woff2")}',
].join('')

const styles: HTMLStyleElement[] = []
afterEach(() => {
  for (const style of styles.splice(0)) style.remove()
})

function kitSheet() {
  const style = document.createElement('style')
  style.textContent = KIT_FACES
  document.head.append(style)
  styles.push(style)
}

/** Each font file answers its own bytes, so the inline data tells which file it came from. */
function serveFonts() {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const name = String(input).split('/').pop()!
    return new Response(new TextEncoder().encode(name))
  })
}

const faces = (css: string) =>
  [...css.matchAll(/@font-face\{([^}]*)\}/g)].map(([, body]) => ({
    family: /font-family:([^;]+)/.exec(body!)?.[1],
    range: /unicode-range:([^;]+)/.exec(body!)?.[1],
    file: atob(/base64,([^)]+)\)/.exec(body!)![1]!),
  }))

describe('the PNG export carries the page fonts inline', () => {
  it('inlines every Inter face with its own unicode-range, Cyrillic included', async () => {
    kitSheet()
    serveFonts()
    expect(faces(await inlineFontFaces('Inter'))).toEqual([
      { family: 'Inter', range: 'U+20-7F,U+A0-FF', file: 'Inter-Variable-a1.woff2' },
      { family: 'Inter', range: 'U+400-45F,U+490-491', file: 'Inter-Variable-Cyrillic-b2.woff2' },
    ])
  })

  it('leaves out a face whose file fails and keeps the faces after it', async () => {
    kitSheet()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const name = String(input).split('/').pop()!
      return name.includes('Cyrillic')
        ? new Response(new TextEncoder().encode(name))
        : new Response('', { status: 404 })
    })
    expect(faces(await inlineFontFaces('Inter')).map((face) => face.file)).toEqual([
      'Inter-Variable-Cyrillic-b2.woff2',
    ])
  })
})

describe('the export measures names in the faces it draws them with', () => {
  it('loads the Cyrillic Inter face at every card weight before measuring', async () => {
    // `document.fonts.load(font)` with no text loads the faces that cover a Latin sample
    // only. An export made before any Cyrillic was painted measured in the fallback font.
    const load = vi.fn(async (_font: string, _text?: string) => [] as FontFace[])
    Object.defineProperty(document, 'fonts', {
      configurable: true,
      value: { ready: Promise.resolve(), load },
    })
    try {
      await canvasMeasure('Inter')
      for (const weight of ['400', '500', '600']) {
        const loads = load.mock.calls.filter(([font]) => font === `${weight} 12px Inter`)
        expect(
          loads.some(([, text]) => /[ґїєі]/i.test(text ?? '')),
          weight,
        ).toBe(true)
        expect(
          loads.some(([, text]) => /[a-z]/i.test(text ?? 'a')),
          weight,
        ).toBe(true)
      }
    } finally {
      Reflect.deleteProperty(document, 'fonts')
    }
  })
})
