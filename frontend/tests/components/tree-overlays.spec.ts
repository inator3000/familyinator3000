import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import type { Tree } from '../../src/api/contracts'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The tree page's overlays: generation labels at the left edge (#42) and the minimap (#41).
// Mykola's window holds his grandparents to his grandchildren (generations -2…+2).

const tree = { ...mykola, mode: 'direct', total: mykola.people.length, home_id: null } as Tree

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

  it('draws none with the setting off', async () => {
    await open({ generationLabels: false })
    canvas().fit(false)
    await nextTick()
    expect(labels()).toEqual([])
  })
})

describe('the minimap', () => {
  async function zoomUntilOverflow() {
    for (let i = 0; i < 6 && !minimap().exists(); i++) {
      canvas().zoomBy(1.5)
      await nextTick()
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
    const frame = minimap().find('.fam-minimap__frame')
    const fx = Number(frame.attributes('x')) + Number(frame.attributes('width')) / 2
    const fy = Number(frame.attributes('y')) + Number(frame.attributes('height')) / 2
    expect(fx).toBeCloseTo(target.x, 1)
    expect(fy).toBeCloseTo(target.y, 1)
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
    send('pointerdown')
    await nextTick()
    send('pointermove', -12)
    await nextTick()
    send('pointerup', -12)
    await nextTick()
    expect(Number(frame().attributes('x'))).toBeCloseTo(fx - 12, 1)
    expect(Number(frame().attributes('y'))).toBeCloseTo(fy, 1)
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
})
