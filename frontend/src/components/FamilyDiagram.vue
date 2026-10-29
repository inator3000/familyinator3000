<script setup lang="ts">
import { useRouter } from 'vue-router'
import { NIcon, NTooltip } from 'naive-ui'
import { GitNetworkOutline } from '@vicons/ionicons5'
import { LoadFailure, SoftButton } from '@inator/ui-kit'
import type { Tree } from '../api/contracts'
import { useIsMobile } from '../lib/viewport'
import { useTreeSettingsStore } from '../stores/treeSettings'
import MiniDiagram from './MiniDiagram.vue'

// The family diagram on a person's family card and the Dashboard's home card, from
// useFamilyDiagram: the family's mini tree, readable on every width (it swipes sideways where it
// is wider than the card), and the line under it (the `line` slot). On a phone the way to the
// full tree sits at that line's end. A failed ask says so with «Try again». A tap on a person
// opens their page.
const props = withDefaults(
  defineProps<{
    tree: Tree | null
    /** Whose diagram it is: the full tree opens on them. */
    personId: string
    failure: string
    retrying: boolean
    /** Whether a tap on `personId` opens their page: not on that page itself. */
    selfLink?: boolean
  }>(),
  { selfLink: true },
)
const emit = defineEmits<{
  retry: []
  addParents: [request: { childId: string; sex: 'male' | 'female' | null }]
}>()

const router = useRouter()
const treeSettings = useTreeSettingsStore()
const isMobile = useIsMobile()

function openPerson(id: string) {
  if (props.selfLink || id !== props.personId) void router.push(`/people/${id}`)
}
function openTree(request: { personId: string }) {
  void router.push({ path: '/tree', query: { focus: request.personId } })
}
</script>

<template>
  <div class="fam-diagram">
    <LoadFailure
      v-if="failure"
      class="fam-diagram__failure"
      :message="failure"
      :retrying="retrying"
      @retry="emit('retry')"
    />
    <MiniDiagram
      v-if="tree"
      :tree="tree"
      :compact="isMobile"
      :selected="personId"
      :newer-on-top="treeSettings.newerOnTop"
      :sides="treeSettings.familySides"
      @select="openPerson"
      @refocus="openPerson"
      @add-parents="(request) => emit('addParents', request)"
      @expand="openTree"
    />
    <div class="fam-diagram__line">
      <div class="fam-diagram__text"><slot name="line" /></div>
      <n-tooltip v-if="isMobile" trigger="hover">
        <template #trigger>
          <SoftButton
            icon-only
            aria-label="Open in tree"
            :to="{ path: '/tree', query: { focus: personId } }"
          >
            <template #icon><n-icon aria-hidden="true" :component="GitNetworkOutline" /></template>
          </SoftButton>
        </template>
        Open in tree
      </n-tooltip>
    </div>
  </div>
</template>

<style scoped>
.fam-diagram__failure {
  margin-bottom: 10px;
}
.fam-diagram__line {
  display: flex;
  margin-top: var(--fam-diagram-line-gap, 8px);
  align-items: center;
  gap: 8px;
}
.fam-diagram__text {
  flex: 1 1 auto;
  min-width: 0;
}
</style>
