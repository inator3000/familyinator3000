<script setup lang="ts">
import { computed, ref } from 'vue'
import { NIcon, useMessage } from 'naive-ui'
import { DownloadOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  FormField,
  FormStack,
  ModalCard,
  ModalFooter,
  SegmentedPicker,
  SoftButton,
  ToggleField,
  useAsyncAction,
} from '@inator/ui-kit'
import { downloadBlob } from '@inator/ui-kit/runtime'
import type { Tree } from '../api/contracts'
import { localDay } from '../lib/dates'
import { type CardLook, cardMetrics } from '../lib/treeCards'
import {
  buildTreeSvg,
  EXPORT_FONT,
  exportFileName,
  exportLayout,
  exportYearsLines,
  LIGHT_PALETTE,
  pngScale,
  sheetSize,
} from '../lib/treeExport'
import { canvasMeasure, portraitUris, screenPalette, svgToPng } from '../lib/treeExportFiles'

/** "Export image": the whole drawn tree as an SVG, or a PNG of it for messengers (#44). */
const props = defineProps<{
  tree: Tree
  look: CardLook
  compact: boolean
  newerOnTop: boolean
  sides: boolean
}>()
const show = defineModel<boolean>('show', { required: true })
const message = useMessage()

type Format = 'svg' | 'png'
type Colours = 'light' | 'screen'
const format = ref<Format>('svg')
const photos = ref(true)
const colours = ref<Colours>('light')
const FORMATS: { value: Format; label: string }[] = [
  { value: 'svg', label: 'SVG' },
  { value: 'png', label: 'PNG' },
]
const COLOURS: { value: Colours; label: string }[] = [
  { value: 'light', label: 'Light (for printing)' },
  { value: 'screen', label: 'As on screen' },
]

/** A PNG of a very wide tree is drawn below 1× (`pngScale`), where names get small. */
const softPng = computed(() => {
  if (!show.value || format.value !== 'png') return false
  const layout = exportLayout(props.tree, props.look, {
    compact: props.compact,
    newerOnTop: props.newerOnTop,
  })
  const { width, height } = sheetSize(layout)
  return pngScale(width, height) < 1
})

const { pending, run: exportImage } = useAsyncAction(async () => {
  try {
    const { tree, look, compact } = props
    const today = localDay()
    const oneRow = exportLayout(tree, look, { compact, newerOnTop: props.newerOnTop })
    const drawn = oneRow.nodes.flatMap((node) =>
      node.kind === 'person' && node.personId ? [node.personId] : [],
    )
    const [measure, uris] = await Promise.all([
      canvasMeasure(EXPORT_FONT),
      photos.value ? portraitUris(tree, drawn, cardMetrics(look, compact).portrait) : null,
    ])
    // A lifespan wider than its card gives every card the years' second row, as on the page.
    const yearsLines = exportYearsLines(tree, look, { compact, measure, today })
    const layout =
      yearsLines === 2
        ? exportLayout(tree, look, { compact, newerOnTop: props.newerOnTop, yearsLines })
        : oneRow
    const picture = buildTreeSvg({
      tree,
      layout,
      look,
      compact,
      sides: props.sides,
      palette: colours.value === 'light' ? LIGHT_PALETTE : screenPalette(),
      photos: uris,
      measure,
      today,
      yearsLines,
    })
    const focus = tree.people.find((person) => person.id === tree.focus_id)
    const name = exportFileName(focus?.display_name ?? '', today, format.value)
    const file =
      format.value === 'svg'
        ? new Blob([picture.svg], { type: 'image/svg+xml' })
        : await svgToPng(picture.svg, picture.width, picture.height)
    downloadBlob(file, name)
    show.value = false
  } catch {
    message.error('Couldn’t export the tree. Try again.')
  }
})
</script>

<template>
  <ModalCard v-model:show="show" title="Export image" size="compact" :busy="pending">
    <FormStack>
      <FormField group label="Format">
        <SegmentedPicker
          v-model="format"
          :options="FORMATS"
          aria-label="Format"
          size="small"
          fit="content"
        />
        <p v-if="softPng" class="tree-export__note" aria-live="polite">
          The tree is too wide for a sharp PNG: names come out small. The SVG keeps them readable at
          any size.
        </p>
      </FormField>
      <ToggleField
        v-model="photos"
        label="Photos"
        on-description="each card shows its photo; a bigger file."
        off-description="a smaller file, with the placeholder in each card."
      />
      <FormField group label="Colours">
        <SegmentedPicker
          v-model="colours"
          :options="COLOURS"
          aria-label="Colours"
          size="small"
          fit="content"
        />
      </FormField>
      <p class="tree-export__note">
        The whole tree as it is drawn now: the same people, card lines and photo size.
      </p>
    </FormStack>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="pending" @click="show = false">Cancel</SoftButton>
        <ActionButton :loading="pending" @click="exportImage">
          <template #icon><n-icon aria-hidden="true" :component="DownloadOutline" /></template>
          Export
        </ActionButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.tree-export__note {
  margin: 0;
  font-size: var(--inator-font-caption);
  line-height: 1.4;
  color: var(--color-text-muted);
}
</style>
