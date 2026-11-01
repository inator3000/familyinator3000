import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import type { Tree } from '../../src/api/contracts'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import { layoutTree } from '../../src/lib/treeLayout'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The tree page's overlays: generation labels at the left edge (#42) and the minimap (#41).
// Mykola's window holds his grandparents to his grandchildren (generations -2…+2).

const tree = { ...mykola, mode: 'direct', total: mykola.people.length, home_id: null } as Tree

/** A fictional tree from Mykola's card: `rows` generations, each a couple's `wide` children
 * (one of whom carries the next row on), or one person a generation for `wide` = 1. */
function builtTree(rows: number, wide: number): Tree {
  const card = mykola.people[0]!
  const people: Tree['people'] = []
  const families: Tree['families'] = []
  const add = (id: string, generation: number) =>
    people.push({ ...card, id, given: id, display_name: id, other_names: [], generation } as never)
  add('p0', -rows + 1)
  for (let row = 1; row < rows; row++) {
    const parent = row === 1 ? 'p0' : `c${row - 1}-0`
    const children = Array.from({ length: wide }, (_, i) => `c${row}-${i}`)
    for (const id of children) add(id, -rows + 1 + row)
    families.push({
      ...mykola.families[0]!,
      id: `f${row}`,
      partner1_id: parent,
      partner2_id: null,
      children: children.map((person_id, position) => ({
        person_id,
        relation1: 'birth',
        relation2: 'birth',
        position,
      })),
    } as never)
  }
  const focus = `c${rows - 1}-0`
  return {
    ...tree,
    focus_id: focus,
    up: rows - 1,
    down: 0,
    people,
    families,
    missing_parents: [],
    more_up: [],
    more_down: [],
    total: people.length,
  } as Tree
}

// happy-dom lays nothing out: the canvas is given a desktop size.
let width = 1000
let height = 700
beforeEach(() => {
  width = 1000
  height = 700
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => width)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(() => height)
})

let wrapper: ReturnType<typeof mount<typeof TreeCanvas>> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
})

type Props = InstanceType<typeof TreeCanvas>['$props']
async function open(props: Partial<Props> = {}) {
  wrapper = mount(TreeCanvas, {
    props: { tree, coverTop: 60, coverBottom: 48, ...props },
    attachTo: document.body,
  })
  await nextTick()
  return wrapper
}

const labels = () =>
  wrapper!.findAll('[aria-label="Generations"] [role="listitem"]').map((item) => ({
    text: item.text(),
    y: Number.parseFloat((item.element as HTMLElement).style.top),
  }))
const minimap = () => wrapper!.find('.fam-minimap')
const topOf = (given: string) =>
  Number.parseFloat(
    wrapper!
      .findAll<HTMLElement>('button.fam-node')
      .find((node) => node.attributes('aria-label')?.startsWith(given))!.element.style.top,
  )
const canvas = () =>
  wrapper!.vm as unknown as { fit: (animate?: boolean) => void; zoomBy: (f: number) => void }
const transform = () => (wrapper!.find('.fam-tree__layer').element as HTMLElement).style.transform

describe('generation labels', () => {
  it('labels each drawn row from the focus, top to bottom, ancestors on top', async () => {
    await open({ generationLabels: true })
    canvas().fit(false)
    await nextTick()
    expect(labels().map((label) => label.text)).toEqual([
      'Grandparents',
      'Parents',
      'Mykola',
      'Children',
      'Grandchildren',
    ])
    // Each label sits on its row: Mykola's on his card's row, below his parents'.
    const ys = labels().map((label) => label.y)
    expect([...ys].sort((a, b) => a - b)).toEqual(ys)
  })

  it('follows newer generations on top: children above, ancestors below', async () => {
    await open({ generationLabels: true, newerOnTop: true })
    canvas().fit(false)
    await nextTick()
    expect(labels().map((label) => label.text)).toEqual([
      'Grandchildren',
      'Children',
      'Mykola',
      'Parents',
      'Grandparents',
    ])
    expect(topOf('Petro Mykolaiovych')).toBeLessThan(topOf('Mykola'))
  })

  it('reads "You" on the Home person’s row', async () => {
    await open({ generationLabels: true, homeId: tree.focus_id })
    canvas().fit(false)
    await nextTick()
    expect(labels().map((label) => label.text)).toContain('You')
    expect(labels().map((label) => label.text)).not.toContain('Mykola')
  })

  it('thins out when zoomed far out, never overlapping, and keeps the focus row', async () => {
    await open({ generationLabels: true })
    canvas().fit(false)
    await nextTick()
    expect(labels()).toHaveLength(5)
    for (let i = 0; i < 8; i++) canvas().zoomBy(1 / 1.5)
    await nextTick()
    const thin = labels()
    expect(thin.length).toBeLessThan(5)
    expect(thin.map((label) => label.text)).toContain('Mykola')
    for (let i = 1; i < thin.length; i++) expect(thin[i]!.y - thin[i - 1]!.y).toBeGreaterThan(32)
  })

  it('leaves the label strip free when fitting the tree', async () => {
    await open({ generationLabels: false })
    canvas().fit(false)
    await nextTick()
    const without = transform()
    wrapper!.unmount()
    await open({ generationLabels: true })
    canvas().fit(false)
    await nextTick()
    // The same tree fitted with labels sits further right (or smaller): a strip stays free.
    const x = (t: string) => Number.parseFloat(t.match(/translate\(([-\d.]+)px/)![1]!)
    const k = (t: string) => Number.parseFloat(t.match(/scale\(([-\d.]+)\)/)![1]!)
    expect(x(transform()) > x(without) || k(transform()) < k(without)).toBe(true)
  })

  it('never puts a label beside the legend in the bottom-left corner', async () => {
    await open({ generationLabels: true, coverBottomLeft: { w: 400, h: 150 } })
    let seen = 0
    // Centred on each person in turn, rows pass through every height of the canvas.
    for (const person of tree.people) {
      ;(wrapper!.vm as unknown as { centreOn: (id: string, a: boolean) => void }).centreOn(
        person.id,
        false,
      )
      await nextTick()
      for (const label of labels()) {
        seen++
        expect(label.y + 16).toBeLessThanOrEqual(height - 150)
      }
    }
    expect(seen).toBeGreaterThan(0)
  })

  it('fits the tree above the corner the legend or its button holds', async () => {
    await open({ coverBottomLeft: { w: 300, h: 240 } })
    canvas().fit(false)
    await nextTick()
    const [, y, k] = /translate\([-\d.]+px, ?([-\d.]+)px\) scale\(([-\d.]+)\)/.exec(transform())!
    const lowest = Number(y) + layoutTree(tree).bounds.maxY * Number(k)
    expect(lowest).toBeLessThanOrEqual(height - 240)
  })

  it('draws none with the setting off', async () => {
    await open({ generationLabels: false })
    canvas().fit(false)
    await nextTick()
    expect(labels()).toEqual([])
  })
  // Misaka 18740: after a manual zoom the row's leftmost card slid under its label.
  for (const compact of [false, true]) {
    it(`yields every label that lies over a card, at any zoom and pan (${compact ? 'phone' : 'desktop'})`, async () => {
      if (compact) [width, height] = [390, 700]
      await open({ generationLabels: true, compact })
      canvas().fit(false)
      await nextTick()
      const yielding = () =>
        wrapper!.findAll('[aria-label="Generations"] [role="listitem"]').map((item) => ({
          y: Number.parseFloat((item.element as HTMLElement).style.top),
          yields: item.classes('fam-gens__label--yield'),
        }))
      // A fitted tree leaves the strip free: every label reads.
      expect(yielding().length).toBeGreaterThan(0)
      expect(yielding().every((label) => !label.yields)).toBe(true)
      /** The cards' boxes on screen, through the layer's transform. */
      const boxes = () => {
        const [x, y, k] = transform()
          .match(/-?[\d.]+/g)!
          .map(Number)
        // Every card with text: people, their repeats and the dashed "add" ghosts.
        return wrapper!.findAll<HTMLElement>('.fam-node').map(({ element: card }) => {
          const [left, top, w, h] = ['left', 'top', 'width', 'height'].map((side) =>
            Number.parseFloat(card.style.getPropertyValue(side)),
          )
          return {
            left: x! + left! * k!,
            top: y! + top! * k!,
            right: x! + (left! + w!) * k!,
            bottom: y! + (top! + h!) * k!,
          }
        })
      }
      const hits = (a: { left: number; right: number; top: number; bottom: number }, b: typeof a) =>
        a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
      // The label's own text sits at the edge: a card there is under it. Past the widest
      // label (92 px on the desktop, 30 on a phone) and its longest run along the edge (two
      // lines on the desktop, up to 150 px of vertical text on a phone), nothing is.
      const edge = compact ? 4 : 12
      const [core, reach, run] = compact ? [10, 30, 76] : [24, 92, 18]
      let [over, clear] = [0, 0]
      for (const k of [0.6, 1, 1.5, 2]) {
        for (const person of tree.people) {
          ;(
            wrapper!.vm as unknown as { centreOn: (id: string, a: boolean, k: number) => void }
          ).centreOn(person.id, false, k)
          await nextTick()
          const cards = boxes()
          for (const label of yielding()) {
            const under = { left: edge, right: edge + core, top: label.y - 4, bottom: label.y + 4 }
            const near = {
              left: edge,
              right: edge + reach + 2,
              top: label.y - run,
              bottom: label.y + run,
            }
            if (cards.some((card) => hits(card, under))) {
              over++
              expect(label.yields).toBe(true)
            } else if (!cards.some((card) => hits(card, near))) {
              clear++
              expect(label.yields).toBe(false)
            }
          }
        }
      }
      expect(over).toBeGreaterThan(0)
      expect(clear).toBeGreaterThan(0)
    })
  }
})

describe('the minimap', () => {
  async function zoomUntilOverflow() {
    for (let i = 0; i < 6 && !minimap().exists(); i++) {
      canvas().zoomBy(1.5)
      await nextTick()
    }
  }

  const box = () => {
    const svg = minimap().find('svg')
    return { w: Number(svg.attributes('width')), h: Number(svg.attributes('height')) }
  }
  const drawn = () => {
    const rect = minimap().find('.fam-minimap__frame')
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((a) => Number(rect.attributes(a)))
    return { x: x!, y: y!, w: w!, h: h! }
  }
  const viewOf = () => {
    const [x, y, k] = transform()
      .match(/translate\(([-\d.]+)px, ([-\d.]+)px\) scale\(([-\d.]+)\)/)!
      .slice(1)
      .map(Number)
    return { x: x!, y: y!, k: k! }
  }
  const press = (type: string, pointerId: number, x: number, y: number) =>
    minimap()
      .find('svg')
      .element.dispatchEvent(
        new PointerEvent(type, { bubbles: true, button: 0, pointerId, clientX: x, clientY: y }),
      )
  /** The canvas point (layout units) a minimap point stands for, from the tree's bounds and
   * the map's drawn size. */
  const layoutAt = (mx: number, my: number, t: Tree = tree) => {
    const { bounds } = layoutTree(t)
    return {
      x: bounds.minX + (mx / box().w) * (bounds.maxX - bounds.minX),
      y: bounds.minY + (my / box().h) * (bounds.maxY - bounds.minY),
    }
  }

  it('appears only when the tree does not fit the canvas', async () => {
    await open({ minimap: true })
    canvas().fit(false)
    await nextTick()
    expect(minimap().exists()).toBe(false)
    await zoomUntilOverflow()
    expect(minimap().exists()).toBe(true)
    canvas().fit(false)
    await nextTick()
    expect(minimap().exists()).toBe(false)
  })

  it('pans the canvas to the spot clicked on the map, and its frame follows', async () => {
    await open({ minimap: true })
    await zoomUntilOverflow()
    canvas().zoomBy(1.5)
    await nextTick()
    const svg = minimap().find('svg')
    const before = transform()
    const w = Number(svg.attributes('width'))
    const h = Number(svg.attributes('height'))
    // A spot outside the frame, in the map corner away from it. happy-dom puts the map at
    // (0, 0): the click's client point is the map point.
    const start = minimap().find('.fam-minimap__frame')
    const left = Number(start.attributes('x')) + Number(start.attributes('width')) / 2 > w / 2
    const target = { x: left ? w * 0.05 : w * 0.95, y: h * 0.1 }
    svg.element.dispatchEvent(
      new PointerEvent('pointerdown', {
        bubbles: true,
        button: 0,
        pointerId: 1,
        clientX: target.x,
        clientY: target.y,
      }),
    )
    svg.element.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1 }))
    await nextTick()
    expect(transform()).not.toBe(before)
    // The spot is now at the visible centre (the drawn frame is clipped at the map's edge).
    const view = viewOf()
    const spot = layoutAt(target.x, target.y)
    expect(view.x + spot.x * view.k).toBeCloseTo(width / 2, 0)
    expect(view.y + spot.y * view.k).toBeCloseTo(height / 2, 0)
  })

  it('drags the frame: the canvas pans by the drag, scaled up from the map', async () => {
    await open({ minimap: true })
    await zoomUntilOverflow()
    const svg = minimap().find('svg')
    const frame = () => minimap().find('.fam-minimap__frame')
    const fx = Number(frame().attributes('x'))
    const fy = Number(frame().attributes('y'))
    const grab = {
      clientX: fx + Number(frame().attributes('width')) / 2,
      clientY: fy + Number(frame().attributes('height')) / 2,
    }
    const send = (type: string, dx = 0) =>
      svg.element.dispatchEvent(
        new PointerEvent(type, {
          bubbles: true,
          button: 0,
          pointerId: 2,
          clientX: grab.clientX + dx,
          clientY: grab.clientY,
        }),
      )
    const start = viewOf()
    send('pointerdown')
    await nextTick()
    send('pointermove', -12)
    await nextTick()
    send('pointerup', -12)
    await nextTick()
    // 12 map pixels left: the view moves by what they stand for (the drawn frame may stop at
    // the map's edge).
    const end = viewOf()
    const step = layoutAt(12, 0).x - layoutAt(0, 0).x
    expect(end.x - start.x).toBeCloseTo(step * start.k, 1)
    expect(end.y).toBeCloseTo(start.y, 1)
  })

  it('is not drawn with the setting off, however far in the tree is zoomed', async () => {
    await open({ minimap: false })
    for (let i = 0; i < 6; i++) canvas().zoomBy(1.5)
    await nextTick()
    expect(minimap().exists()).toBe(false)
  })

  it('on a phone wakes during a pan and sleeps about a second after it', async () => {
    width = 390
    height = 700
    vi.useFakeTimers()
    await open({ minimap: true, compact: true })
    await zoomUntilOverflow()
    expect(minimap().exists()).toBe(true)
    const awake = () => minimap().classes('fam-minimap--awake')
    // Orientation only: it takes no input.
    expect(minimap().attributes('aria-hidden')).toBe('true')
    expect(awake()).toBe(false)
    const host = wrapper!.find('.fam-tree').element
    const at = (type: string, x: number) =>
      host.dispatchEvent(
        new PointerEvent(type, {
          bubbles: true,
          button: 0,
          pointerId: 3,
          clientX: x,
          clientY: 300,
        }),
      )
    at('pointerdown', 200)
    at('pointermove', 150)
    await nextTick()
    expect(awake()).toBe(true)
    at('pointerup', 150)
    vi.advanceTimersByTime(500)
    await nextTick()
    expect(awake()).toBe(true)
    vi.advanceTimersByTime(600)
    await nextTick()
    expect(awake()).toBe(false)

    // A pinch: it wakes the map, and a release without a last move still puts it to sleep.
    const finger = (type: string, id: number, x: number) =>
      host.dispatchEvent(
        new PointerEvent(type, {
          bubbles: true,
          button: 0,
          pointerId: id,
          clientX: x,
          clientY: 300,
        }),
      )
    finger('pointerdown', 4, 150)
    finger('pointerdown', 5, 250)
    finger('pointermove', 5, 300)
    await nextTick()
    expect(awake()).toBe(true)
    finger('pointerup', 4, 150)
    finger('pointerup', 5, 300)
    vi.advanceTimersByTime(1100)
    await nextTick()
    expect(awake()).toBe(false)
  })

  it('keeps its band along the bottom free when the tree is fitted', async () => {
    // A wide, low canvas: the fit is bound by the height, so the tree reaches the bottom.
    width = 3000
    height = 500
    await open({ minimap: true })
    await zoomUntilOverflow()
    const map = minimap()
    const mapTop =
      height -
      Number.parseFloat((map.element as HTMLElement).style.bottom) -
      Number(map.find('svg').attributes('height'))
    canvas().fit(false)
    await nextTick()
    const [, y, k] = transform()
      .match(/translate\(([-\d.]+)px, ([-\d.]+)px\) scale\(([-\d.]+)\)/)!
      .slice(1)
      .map(Number)
    const lowest = Math.max(
      ...wrapper!
        .findAll<HTMLElement>('.fam-node')
        .map(
          (node) =>
            Number.parseFloat(node.element.style.top) +
            Number.parseFloat(node.element.style.height),
        ),
    )
    expect(y! + lowest * k!).toBeLessThanOrEqual(mapTop)
  })

  it('fills a 5:2 box with a wide, shallow tree, and its centre jumps the tree’s centre in view', async () => {
    const wide = builtTree(3, 30)
    const { bounds } = layoutTree(wide)
    expect((bounds.maxX - bounds.minX) / (bounds.maxY - bounds.minY)).toBeGreaterThan(9)
    await open({ tree: wide, minimap: true })
    for (let i = 0; i < 8; i++) canvas().zoomBy(1.5)
    await nextTick()
    expect(box()).toEqual({ w: 200, h: 80 })
    // The blocks reach all four edges of the map.
    const numbers = (minimap().find('.fam-minimap__blocks').attributes('d') ?? '')
      .split(/M/)
      .filter(Boolean)
      .map((block) => block.match(/[-\d.]+/g)!.map(Number))
    expect(Math.min(...numbers.map(([x]) => x!))).toBe(0)
    expect(Math.min(...numbers.map(([, y]) => y!))).toBe(0)
    expect(Math.max(...numbers.map(([x, , w]) => x! + w!))).toBeCloseTo(200, 0)
    expect(Math.max(...numbers.map(([, y, , h]) => y! + h!))).toBeCloseTo(80, 0)
    // The map's centre is the tree's centre: clicking it puts that at the visible centre.
    press('pointerdown', 6, 100, 40)
    press('pointerup', 6, 100, 40)
    await nextTick()
    const view = viewOf()
    expect(view.x + ((bounds.minX + bounds.maxX) / 2) * view.k).toBeCloseTo(width / 2, 0)
    expect(view.y + ((bounds.minY + bounds.maxY) / 2) * view.k).toBeCloseTo(height / 2, 0)
    const frame = drawn()
    expect(frame.x + frame.w / 2).toBeCloseTo(100, 1)
    expect(frame.y + frame.h / 2).toBeCloseTo(40, 1)
  })

  it('gives a deep line of twelve generations a 3:4 box', async () => {
    await open({ tree: builtTree(12, 1), minimap: true })
    for (let i = 0; i < 4; i++) canvas().zoomBy(1.5)
    await nextTick()
    expect(box()).toEqual({ w: 90, h: 120 })
  })

  it('draws all four sides of a frame taller than the tree, and drags it by the whole view', async () => {
    const wide = builtTree(3, 30)
    const { bounds } = layoutTree(wide)
    await open({ tree: wide, minimap: true })
    canvas().fit(false)
    await nextTick()
    canvas().zoomBy(1.5)
    await nextTick()
    // Off-centre, a quarter down the map: the tree is wider than the canvas and lower than
    // it, so the view reaches past the map's top and bottom, and the drawn frame's centre is
    // not the view's.
    press('pointerdown', 7, 100, 20)
    press('pointerup', 7, 100, 20)
    await nextTick()
    const start = viewOf()
    expect((bounds.maxY - bounds.minY) * start.k).toBeLessThan(height)
    expect(minimap().exists()).toBe(true)
    const frame = drawn()
    expect(frame.y).toBeCloseTo(0.625, 3)
    expect(frame.y + frame.h).toBeCloseTo(80 - 0.625, 3)
    expect(frame.x).toBeGreaterThan(0)
    expect(frame.x + frame.w).toBeLessThan(200)
    // Hold it at the drawn frame's centre and drag 12 map pixels left and 4 down: the view
    // follows the whole frame, at each axis's own scale, without a jump on the first move.
    const sx = 200 / (bounds.maxX - bounds.minX)
    const sy = 80 / (bounds.maxY - bounds.minY)
    const grab = { x: frame.x + frame.w / 2, y: frame.y + frame.h / 2 }
    press('pointerdown', 7, grab.x, grab.y)
    press('pointermove', 7, grab.x, grab.y)
    await nextTick()
    expect(viewOf()).toEqual(start)
    press('pointermove', 7, grab.x - 12, grab.y + 4)
    press('pointerup', 7, grab.x - 12, grab.y + 4)
    await nextTick()
    const end = viewOf()
    expect(end.x - start.x).toBeCloseTo((12 / sx) * start.k, 1)
    expect(end.y - start.y).toBeCloseTo((-4 / sy) * start.k, 1)
    expect(drawn().x).toBeCloseTo(frame.x - 12, 1)
  })

  it('grips the sliver drawn at the map’s edge instead of jumping', async () => {
    await open({ tree: builtTree(3, 30), minimap: true })
    for (let i = 0; i < 4; i++) canvas().zoomBy(1.5)
    await nextTick()
    // Drag the frame until its left edge is half a pixel inside the map's right edge.
    const frame = drawn()
    const grab = { x: frame.x + frame.w / 2, y: frame.y + frame.h / 2 }
    const to = 199.5 + frame.w / 2
    press('pointerdown', 8, grab.x, grab.y)
    press('pointermove', 8, to, grab.y)
    press('pointerup', 8, to, grab.y)
    await nextTick()
    // The sliver is drawn at the frame's least width, inside the map.
    const sliver = drawn()
    expect(sliver.w).toBe(14)
    expect(sliver.x + sliver.w).toBeLessThan(200)
    // A press on the sliver holds the frame: nothing moves until the pointer does.
    const start = viewOf()
    press('pointerdown', 9, sliver.x + 1, grab.y)
    press('pointermove', 9, sliver.x + 1, grab.y)
    await nextTick()
    expect(viewOf().x).toBeCloseTo(start.x, 6)
    expect(viewOf().y).toBeCloseTo(start.y, 6)
    press('pointerup', 9, sliver.x + 1, grab.y)
  })

  it('draws a view narrower than the least size as a window, and grips it anywhere', async () => {
    const wide = builtTree(3, 80)
    await open({ tree: wide, minimap: true })
    for (let i = 0; i < 8; i++) canvas().zoomBy(1.5)
    await nextTick()
    // The whole view on the map: the canvas is 1000 × 700 with nothing covering it.
    const view = viewOf()
    const left = layoutAt(0, 0, wide)
    const perMap = layoutAt(1, 1, wide)
    const toMap = (screen: number, axis: 'x' | 'y') =>
      ((screen - view[axis]) / view.k - left[axis]) / (perMap[axis] - left[axis])
    const whole = { x: toMap(0, 'x'), w: toMap(width, 'x') - toMap(0, 'x') }
    expect(whole.w).toBeLessThan(8)
    const frame = drawn()
    expect(frame.w).toBe(14)
    expect(frame.x + frame.w / 2).toBeCloseTo(whole.x + whole.w / 2, 1)
    expect(frame.x).toBeGreaterThanOrEqual(0)
    expect(frame.x + frame.w).toBeLessThanOrEqual(box().w)
    // A press on the drawn frame outside the view holds it: nothing moves.
    const y = frame.y + frame.h / 2
    const at = frame.x + 1
    expect(at).toBeLessThan(whole.x)
    press('pointerdown', 11, at, y)
    press('pointermove', 11, at, y)
    await nextTick()
    expect(viewOf().x).toBeCloseTo(view.x, 6)
    expect(viewOf().y).toBeCloseTo(view.y, 6)
    // A drag pans by the view itself: 12 map pixels stand for what they cover on the tree.
    press('pointermove', 11, at - 12, y)
    press('pointerup', 11, at - 12, y)
    await nextTick()
    const step = layoutAt(12, 0, wide).x - layoutAt(0, 0, wide).x
    expect(viewOf().x - view.x).toBeCloseTo(step * view.k, 1)
  })

  it('moves up above the legend where the canvas is too narrow for both', async () => {
    width = 700
    await open({ minimap: true, coverBottomLeft: { w: 500, h: 80 } })
    await zoomUntilOverflow()
    expect((minimap().element as HTMLElement).style.bottom).toBe('88px')
    wrapper!.unmount()
    width = 1400
    await open({ minimap: true, coverBottomLeft: { w: 500, h: 80 } })
    await zoomUntilOverflow()
    expect((minimap().element as HTMLElement).style.bottom).toBe('12px')
  })

  it('moves up above an open legend on a phone, and stays down beside the button', async () => {
    width = 390
    await open({ compact: true, minimap: true, coverBottomLeft: { w: 380, h: 200 } })
    await zoomUntilOverflow()
    expect((minimap().element as HTMLElement).style.bottom).toBe('208px')
    wrapper!.unmount()
    await open({ compact: true, minimap: true, coverBottomLeft: { w: 46, h: 46 } })
    await zoomUntilOverflow()
    expect((minimap().element as HTMLElement).style.bottom).toBe('32px')
  })
})
