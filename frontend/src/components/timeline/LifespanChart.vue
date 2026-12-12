<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { Eyebrow } from '@inator3000/ui-kit/v2'
import type { Lifespan, PersonSummary, TimelinePeople } from '../../api/contracts'
import { givenName, shortName } from '../../lib/people'
import {
  type Axis,
  type AxisBounds,
  axisPercent,
  type BarShape,
  barShape,
  chartAxis,
  generationLabel,
  groupByGeneration,
  labelledTicks,
} from '../../lib/timeline'
import ProofMark from '../ProofMark.vue'

type GenerationCount = TimelinePeople['generations'][number]

/**
 * One bar per person on a shared year axis, grouped by generation from the focus. Approximate
 * ends fade, conflicting ends are hatched, the living run on past the "today" line, an unknown
 * end is a short faded stub. The chart scrolls inside its own frame: the year axis sticks to
 * the top and the names to the left edge, so the page itself never scrolls sideways.
 *
 * A big scope comes a page at a time (`#more` holds the parent's `AutoLoadMore`, at the
 * frame's bottom): the axis and the generations' counts are the whole scope's, from the
 * server, so they stay put as pages come.
 */
const props = withDefaults(
  defineProps<{
    people: readonly Lifespan[]
    focus: PersonSummary | null
    bounds: AxisBounds
    /** The people per generation in the whole scope; the loaded rows' count without it. */
    generations?: readonly GenerationCount[]
    today?: number
  }>(),
  { generations: () => [], today: () => new Date().getFullYear() },
)

/** Pixels per year at the least: a phone scrolls the frame, a desktop fits most families. */
const PX_PER_YEAR = 4.5

const axis = computed<Axis>(() => chartAxis(props.bounds, props.today))
const x = (year: number) => axisPercent(axis.value, year)
const minWidth = computed(() => Math.round((axis.value.to - axis.value.from) * PX_PER_YEAR))

// The frame's width sets the scale on a desktop; tick labels that would crowd are left out.
const frame = ref<HTMLElement | null>(null)
const frameWidth = ref(0)
let observer: ResizeObserver | null = null
onMounted(() => {
  if (!frame.value || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(([entry]) => {
    frameWidth.value = entry?.contentRect.width ?? 0
    measureBelow()
  })
  observer.observe(frame.value)
})
onBeforeUnmount(() => observer?.disconnect())

// More rows below the frame's bottom edge (a big family): the edge fades so it reads as cut.
const moreBelow = ref(false)
function measureBelow() {
  const box = frame.value
  moreBelow.value = !!box && box.scrollTop + box.clientHeight < box.scrollHeight - 4
}
const tickLabels = computed(() => {
  const span = axis.value.to - axis.value.from
  return new Set(labelledTicks(axis.value, Math.max(frameWidth.value, minWidth.value) / span))
})

/**
 * When the chart is wider than its frame (a phone), bring the focus' bar start to about a
 * quarter from the left edge, on mount (the parent mounts a chart per person and scope); a
 * later page leaves the frame where it was scrolled.
 */
function showFocus() {
  const box = frame.value
  const focusRow = props.people.find((lifespan) => lifespan.person.id === props.focus?.id)
  const shape = focusRow ? barShape(focusRow, props.today) : null
  if (!box || !shape) return
  const view = box.clientWidth
  const total = box.scrollWidth
  if (total <= view) return
  const start = (x(shape.from) / 100) * total
  box.scrollLeft = Math.min(Math.max(start - view / 4, 0), total - view)
}
watch(
  () => props.people,
  () => void nextTick(measureBelow),
  { flush: 'post' },
)
onMounted(() => {
  showFocus()
  measureBelow()
})

interface Row {
  lifespan: Lifespan
  name: string
  shape: BarShape | null
  label: string
  conflict: boolean
}
const counts = computed(
  () => new Map(props.generations.map((item) => [item.generation, item.count])),
)
const groups = computed(() =>
  groupByGeneration(props.people).map((group) => ({
    key: String(group.generation),
    count: counts.value.get(group.generation) ?? group.people.length,
    label: generationLabel(group.generation, props.focus ? givenName(props.focus) : ''),
    rows: group.people.map<Row>((lifespan) => {
      const name = shortName(lifespan.person)
      const shape = barShape(lifespan, props.today)
      const conflict = shape?.start === 'conflict' || shape?.end === 'conflict'
      const years = lifespan.person.lifespan
      return {
        lifespan,
        name,
        shape,
        conflict,
        label: [name, years, conflict ? 'conflicting dates' : ''].filter(Boolean).join(', '),
      }
    }),
  })),
)

/** Late lives put their label at the bar's end, so it never runs off the chart. */
function labelStyle(shape: BarShape | null): Record<string, string> {
  if (!shape) return {}
  const start = x(shape.from)
  if (start > 58) return { marginLeft: 'auto', marginRight: `${100 - x(shape.to)}%` }
  return { marginLeft: `${start}%` }
}
const labelRight = (shape: BarShape | null) => !!shape && x(shape.from) > 58
</script>

<template>
  <div class="tl-chart">
    <div
      ref="frame"
      class="tl-chart__frame"
      :class="{ 'tl-chart__frame--more': moreBelow }"
      role="region"
      tabindex="0"
      aria-label="Lifespans, scrolls sideways"
      @scroll.passive="measureBelow"
    >
      <div class="tl-chart__canvas" :style="{ minWidth: `${minWidth}px` }">
        <div class="tl-chart__axis" aria-hidden="true">
          <span
            v-for="tick in axis.ticks.filter((year) => tickLabels.has(year))"
            :key="tick"
            class="tl-chart__tick"
            data-tick
            :style="{ left: `${x(tick)}%` }"
            >{{
              tick
            }}</span
          >
          <span class="tl-chart__today-label" :style="{ left: `${x(axis.today)}%` }">today</span>
        </div>
        <div class="tl-chart__body">
          <div class="tl-chart__grid" aria-hidden="true">
            <span
              v-for="tick in axis.ticks"
              :key="tick"
              class="tl-chart__gridline"
              :style="{ left: `${x(tick)}%` }"
            />
            <span class="tl-chart__today" :style="{ left: `${x(axis.today)}%` }" />
          </div>
          <section
            v-for="group in groups"
            :key="group.key"
            class="tl-group"
            :data-generation="group.key"
          >
            <Eyebrow as="h3" class="tl-group__label">
              {{ group.label }} <span class="tl-group__count">{{ group.count }}</span>
            </Eyebrow>
            <ul class="tl-group__rows">
              <li v-for="row in group.rows" :key="row.lifespan.person.id">
                <RouterLink
                  class="tl-row"
                  :class="{ 'is-focus': row.lifespan.person.id === focus?.id }"
                  :to="`/people/${row.lifespan.person.id}`"
                  :aria-label="row.label"
                  :data-start="row.shape?.start ?? 'none'"
                  :data-end="row.shape?.end ?? 'none'"
                >
                  <span
                    class="tl-row__label"
                    :class="{ 'is-right': labelRight(row.shape) }"
                    :style="labelStyle(row.shape)"
                  >
                    <b class="tl-row__name">{{ row.name }}</b>
                    <span class="tl-row__years">{{ row.lifespan.person.lifespan }}</span>
                    <ProofMark v-if="row.conflict" state="conflicting" :size="11" />
                    <ProofMark v-else-if="row.lifespan.person.living" state="living" :size="11" />
                  </span>
                  <span class="tl-row__track" aria-hidden="true">
                    <span
                      v-if="row.shape"
                      class="tl-bar"
                      :class="[`tl-bar--start-${row.shape.start}`, `tl-bar--end-${row.shape.end}`]"
                      :style="{
                        left: `${x(row.shape.from)}%`,
                        width: `${Math.max(x(row.shape.to) - x(row.shape.from), 0.6)}%`,
                      }"
                    >
                      <span
                        v-if="row.shape.start === 'conflict'"
                        class="tl-bar__hatch tl-bar__hatch--start"
                      />
                      <span
                        v-if="row.shape.end === 'conflict'"
                        class="tl-bar__hatch tl-bar__hatch--end"
                      />
                    </span>
                    <span
                      v-if="row.shape?.end === 'open'"
                      class="tl-bar__tail"
                      :style="{ left: `${x(axis.today)}%`, width: `${100 - x(axis.today)}%` }"
                    />
                  </span>
                </RouterLink>
              </li>
            </ul>
          </section>
        </div>
      </div>
      <div class="tl-chart__more"><slot name="more" /></div>
    </div>
    <ul class="tl-legend" aria-label="How to read the bars">
      <li><span class="tl-legend__bar" />Lifespan</li>
      <li><span class="tl-legend__bar tl-bar--end-approx" />Approximate</li>
      <li>
        <span class="tl-legend__bar tl-legend__bar--conflict"
          ><span class="tl-bar__hatch tl-bar__hatch--end" /></span
        >
        Records conflict
      </li>
      <li><span class="tl-legend__bar tl-legend__bar--living" />Living, open past today</li>
    </ul>
  </div>
</template>

<style scoped>
.tl-chart {
  --tl-bar: var(--color-brand);
  --tl-bar-living: color-mix(in srgb, var(--color-brand) 60%, var(--fam-living));
  --tl-bg: var(--inator-page-card-background, var(--color-surface-1));
  min-width: 0;
}
/* The frame scrolls both ways inside the card; the page never scrolls sideways. */
.tl-chart__frame {
  max-height: min(64vh, 560px);
  overflow: auto;
  overscroll-behavior-x: contain;
  border-radius: 8px;
}
.tl-chart__frame--more {
  mask-image: linear-gradient(to bottom, #000 calc(100% - 48px), transparent);
}
.tl-chart__frame:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 2px;
}
.tl-chart__canvas {
  position: relative;
  width: 100%;
}
.tl-chart__axis {
  position: sticky;
  top: 0;
  z-index: 4;
  height: 26px;
  background: var(--tl-bg);
  border-bottom: 1px solid var(--color-divider);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  color: var(--color-text-dim);
}
.tl-chart__tick {
  position: absolute;
  top: 6px;
  transform: translateX(-50%);
}
.tl-chart__today-label {
  position: absolute;
  top: 6px;
  transform: translateX(-100%);
  padding-right: 4px;
  font-weight: 700;
  color: var(--color-brand);
}
.tl-chart__body {
  position: relative;
  padding-bottom: 6px;
}
/* The next page's sentinel and button: under the rows, as wide as the frame. */
.tl-chart__more {
  position: sticky;
  left: 0;
  width: 100%;
}
.tl-chart__grid {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.tl-chart__gridline {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 1px;
  background: var(--color-divider);
  opacity: 0.6;
}
.tl-chart__today {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 1px;
  background: color-mix(in srgb, var(--color-brand) 60%, transparent);
}
.tl-group {
  position: relative;
}
.tl-group__label {
  position: sticky;
  left: 0;
  z-index: 2;
  display: block;
  width: max-content;
  margin: 0;
  padding: 10px 6px 2px 2px;
  background: var(--tl-bg);
  border-radius: 0 0 6px 0;
}
.tl-group__count {
  margin-left: 4px;
  color: var(--color-text-dim);
  font-variant-numeric: tabular-nums;
}
.tl-group__rows {
  margin: 0;
  padding: 0;
  list-style: none;
}
.tl-row {
  position: relative;
  z-index: 1;
  display: block;
  height: 34px;
  color: inherit;
  text-decoration: none;
  border-radius: 6px;
}
.tl-row:hover .tl-bar,
.tl-row:focus-visible .tl-bar {
  filter: brightness(1.18);
}
.tl-row:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: -2px;
}
/* The name rides above its bar and sticks to the frame's edge while the chart scrolls. */
.tl-row__label {
  position: sticky;
  left: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  width: max-content;
  max-width: 100%;
  height: 18px;
  padding: 0 4px;
  overflow: hidden;
  font-size: 12px;
  line-height: 16px;
  white-space: nowrap;
  background: var(--tl-bg);
  border-radius: 4px;
}
.tl-row__label.is-right {
  left: auto;
  right: 0;
}
.tl-row__name {
  font-weight: 600;
  color: var(--color-text-strong);
}
.is-focus .tl-row__name {
  color: var(--color-brand);
}
.tl-row__years {
  font-size: 11px;
  color: var(--color-text-dim);
  font-variant-numeric: tabular-nums;
}
.tl-row__track {
  position: absolute;
  left: 0;
  right: 0;
  top: 20px;
  height: 8px;
}
.tl-bar {
  position: absolute;
  top: 0;
  bottom: 0;
  overflow: hidden;
  background: var(--tl-bar);
  border-radius: 3px;
}
/* Approximate and unknown ends fade out; a stub for an unknown end is short and faint. */
.tl-bar--start-approx,
.tl-bar--start-unknown {
  -webkit-mask-image: linear-gradient(90deg, transparent, #000 18px);
  mask-image: linear-gradient(90deg, transparent, #000 18px);
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
}
.tl-bar--end-approx,
.tl-bar--end-unknown {
  -webkit-mask-image: linear-gradient(90deg, #000 calc(100% - 22px), transparent);
  mask-image: linear-gradient(90deg, #000 calc(100% - 22px), transparent);
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
}
.tl-bar:is(.tl-bar--start-approx, .tl-bar--start-unknown):is(
  .tl-bar--end-approx,
  .tl-bar--end-unknown
) {
  -webkit-mask-image: linear-gradient(
    90deg,
    transparent,
    #000 18px,
    #000 calc(100% - 22px),
    transparent
  );
  mask-image: linear-gradient(90deg, transparent, #000 18px, #000 calc(100% - 22px), transparent);
}
.tl-bar--start-unknown,
.tl-bar--end-unknown {
  opacity: 0.55;
}
.tl-bar--end-open {
  background: linear-gradient(90deg, var(--tl-bar), var(--tl-bar-living));
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
}
.tl-bar__tail {
  position: absolute;
  top: 0;
  bottom: 0;
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--tl-bar-living) 55%, transparent),
    transparent
  );
}
/* Conflicting claims: the end is hatched in the conflict colour. */
.tl-bar__hatch {
  position: absolute;
  top: 0;
  bottom: 0;
  width: min(14px, 50%);
  background: repeating-linear-gradient(
    135deg,
    var(--fam-conflict) 0 2px,
    color-mix(in srgb, var(--fam-conflict) 15%, var(--tl-bg)) 2px 4px
  );
}
.tl-bar__hatch--start {
  left: 0;
}
.tl-bar__hatch--end {
  right: 0;
}
.tl-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
  font-size: 11.5px;
  color: var(--color-text-muted);
}
.tl-legend li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.tl-legend__bar {
  position: relative;
  display: inline-block;
  width: 26px;
  height: 6px;
  overflow: hidden;
  background: var(--tl-bar);
  border-radius: 3px;
}
.tl-legend__bar--living {
  background: linear-gradient(90deg, var(--tl-bar), transparent);
}
</style>
