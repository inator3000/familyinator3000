<script setup lang="ts">
import { useRouter } from 'vue-router'
import { NIcon, NTooltip } from 'naive-ui'
import { GitNetworkOutline } from '@vicons/ionicons5'
import { LoadFailure, SegmentedPicker, SoftButton } from '@inator/ui-kit'
import type { Tree } from '../api/contracts'
import { FAMILY_VIEWS, type FamilyView } from '../lib/familyDiagram'
import { useIsMobile, usePhoneFamily } from '../lib/viewport'
import { useTreeSettingsStore } from '../stores/treeSettings'
import PhoneFamily from './PhoneFamily.vue'
import TreeCanvas from './TreeCanvas.vue'

// The family diagram on a person's family card and the Dashboard's home card, from
// useFamilyDiagram. On a phone (≤ 600 px) it starts with the «Family / Tree» switch and the way
// to the full tree; a failed ask for the other window says so with «Try again». A tap on a
// person opens their page.
const props = withDefaults(
  defineProps<{
    tree: Tree
    /** `tree` holds the cards' window (useFamilyDiagram's `phone`). */
    cards: boolean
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
const view = defineModel<FamilyView>('view', { required: true })

const router = useRouter()
const treeSettings = useTreeSettingsStore()
const isMobile = useIsMobile()
const phoneWidth = usePhoneFamily()

function openPerson(id: string) {
  if (props.selfLink || id !== props.personId) void router.push(`/people/${id}`)
}
function openTree(request: { personId: string }) {
  void router.push({ path: '/tree', query: { focus: request.personId } })
}
</script>

<template>
  <div class="fam-diagram">
    <div v-if="phoneWidth" class="fam-diagram__bar">
      <SegmentedPicker
        v-model="view"
        class="fam-diagram__switch"
        :options="FAMILY_VIEWS"
        aria-label="Show the family as"
        size="small"
        fit="content"
      />
      <n-tooltip trigger="hover">
        <template #trigger>
          <SoftButton
            icon-only
            aria-label="Open in tree"
            :to="{ path: '/tree', query: { focus: personId } }"
          >
            <template #icon><n-icon :component="GitNetworkOutline" /></template>
          </SoftButton>
        </template>
        Open in tree
      </n-tooltip>
    </div>
    <LoadFailure
      v-if="failure"
      class="fam-diagram__failure"
      :message="failure"
      :retrying="retrying"
      @retry="emit('retry')"
    />
    <PhoneFamily v-if="cards" :tree="tree" :self-link="selfLink" />
    <TreeCanvas
      v-else
      :tree="tree"
      mode="mini"
      :compact="isMobile"
      :selected="personId"
      :newer-on-top="treeSettings.newerOnTop"
      :sides="treeSettings.familySides"
      @select="openPerson"
      @refocus="openPerson"
      @add-parents="(request) => emit('addParents', request)"
      @expand="openTree"
    />
  </div>
</template>

<style scoped>
.fam-diagram__bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.fam-diagram__switch {
  flex: 1 1 auto;
  min-width: 0;
}
.fam-diagram__failure {
  margin-bottom: 10px;
}
</style>
