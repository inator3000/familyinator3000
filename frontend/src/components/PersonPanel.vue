<script setup lang="ts">
import { type Component, computed, onBeforeUnmount, watch } from 'vue'
import { NTooltip } from 'naive-ui'
import {
  AlertCircle,
  ArrowDownOutline,
  ArrowUpOutline,
  ChevronDownOutline,
  ChevronUpOutline,
  CloseOutline,
  CreateOutline,
  GitNetworkOutline,
  HeartOutline,
  LocateOutline,
  OpenOutline,
  PeopleOutline,
} from '@vicons/ionicons5'
import { Button, Icon, Row, SectionHeader, ToneChip, useMediaQuery } from '@inator/ui-kit/v2'
// Controlled show state keeps the tree sheet open while this menu is in use; v2 has no show model.
import { ActionMenu } from '@inator/ui-kit'
import type { Person, RelativeKind, TreePerson } from '../api/contracts'
import type { RelationLanguage } from '../lib/treePath'
import {
  bornAs,
  conflictHint,
  conflictTexts,
  familyChoices,
  otherScriptNames,
  relativeLines,
  shortName,
  vitalLines,
} from '../lib/people'
import DateText from './DateText.vue'
import Portrait from './Portrait.vue'
import ProofChip from './ProofChip.vue'

const props = defineProps<{
  person: TreePerson
  /** The full record, once loaded: relatives and the competing claims. */
  detail: Person | null
  /** The full record could not be loaded. */
  failed?: boolean
  mobile: boolean
  isFocus: boolean
  /** How the person is related to the member's Home person: "Your great-uncle · 1/8". */
  kinship?: string
  /** The path from the Home person to this person is drawn ("Show path" reads "Hide path"). */
  pathShown?: boolean
  /** The tree is in research mode and the member may write: edit, "Edit family" and the
   * quick-add show. Otherwise the panel is for looking. */
  editable?: boolean
  /** Read-only while an import or undo runs (Misaka 20484): its edit actions are off. */
  locked?: boolean
  /** The tree draws children above and ancestors below: Parent points down, Child up. */
  newerOnTop?: boolean
  /** Relation names for the Relatives rows: the tree's View → Cards setting. */
  relationLanguage?: RelationLanguage
}>()
const expanded = defineModel<boolean>('expanded', { default: false })
/** The "Edit family…" menu is open (the tree page lets Esc close it before the path). */
const menuOpen = defineModel<boolean>('menuOpen', { default: false })
// The menu goes with its person (another one may have a single family, or none), with research
// mode and with the panel, however it was left: it never stays marked open behind them.
watch(
  () => [props.person.id, props.editable],
  () => (menuOpen.value = false),
)
onBeforeUnmount(() => (menuOpen.value = false))
const emit = defineEmits<{
  centre: []
  edit: []
  add: [relation: RelativeKind]
  select: [personId: string]
  editFamily: [familyId: string]
  /** Draw (or clear) the path from the Home person. */
  path: []
  /** The desktop panel's ×: hide the panel and clear the selection. */
  close: []
}>()

// As the kit's CardAction: a tap on a touch screen, whatever its width, would leave the
// tooltip standing over the panel.
const canHover = useMediaQuery('(hover: hover)')

// "Spouse", not "Partner": next to "Parent" the two read alike at a glance (the record and the
// API keep `partner`). Each has its own icon: up, a heart, down, side by side. Parent and Child
// point where the tree draws them, so they swap with "Children above, ancestors below".
const quickAdd = computed<{ relation: RelativeKind; label: string; icon: Component }[]>(() => {
  const up = props.newerOnTop ? ArrowDownOutline : ArrowUpOutline
  const down = props.newerOnTop ? ArrowUpOutline : ArrowDownOutline
  return [
    { relation: 'parent', label: 'Parent', icon: up },
    { relation: 'partner', label: 'Spouse', icon: HeartOutline },
    { relation: 'child', label: 'Child', icon: down },
    { relation: 'sibling', label: 'Sibling', icon: PeopleOutline },
  ]
})
const conflicts = computed(() =>
  props.detail?.id === props.person.id
    ? conflictTexts(props.detail)
    : props.person.conflict
      ? [conflictHint(props.person.conflicts)]
      : [],
)
const relatives = computed(() =>
  props.detail?.id === props.person.id ? relativeLines(props.detail, props.relationLanguage) : [],
)
const loading = computed(() => props.detail?.id !== props.person.id)
/** A relative's row is a link to their profile (a new tab on Cmd/Ctrl+click, a middle click or
 * a long press); a plain click or tap selects them on the tree instead. */
function select(event: MouseEvent, personId: string) {
  event.preventDefault()
  emit('select', personId)
}
const families = computed(() =>
  props.detail?.id === props.person.id ? familyChoices(props.detail) : [],
)
const familyMenu = computed(() =>
  families.value.map((family) => ({ key: family.familyId, label: family.label })),
)
// The same name in another script (Микола Петрович Коваленко); the person page lists the rest.
const otherScript = computed(() => otherScriptNames(props.person).slice(0, props.mobile ? 1 : 2))
</script>

<template>
  <aside
    class="fam-panel inator-glass"
    :class="{ 'fam-panel--mobile': mobile, 'fam-panel--expanded': mobile && expanded }"
    :aria-label="`Selected: ${person.display_name}`"
  >
    <header class="fam-panel__head">
      <Portrait
        :id="person.id"
        :url="person.portrait_url"
        :size="mobile ? 42 : 52"
        shape="rounded"
      />
      <div class="fam-panel__title">
        <h2 class="fam-panel__name">{{ person.display_name }}</h2>
        <div v-if="kinship" class="fam-panel__kin">
          <span>{{ kinship }}</span>
          <Button size="small" @click="emit('path')">
            <template #icon
              ><Icon aria-hidden="true"><component :is="GitNetworkOutline" /></Icon></template
            >
            {{ pathShown ? 'Hide path' : 'Show path' }}
          </Button>
        </div>
        <div v-if="bornAs(person)" class="fam-panel__other">{{ bornAs(person) }}</div>
        <div v-for="name in otherScript" :key="name.display" class="fam-panel__other">{{
          name.display
        }}</div>
        <div class="fam-panel__life">
          <div v-for="line in vitalLines(person)" :key="line" class="fam-panel__vital">
            {{ line }}
          </div>
        </div>
      </div>
      <!-- The desktop's × over the pencil, so the name keeps its width; a phone's pair in a row. -->
      <div class="fam-panel__actions">
        <n-tooltip v-if="!mobile" :disabled="!canHover">
          <template #trigger>
            <Button
              size="small"
              variant="quiet"
              icon-only
              aria-label="Close"
              @click="emit('close')"
            >
              <template #icon
                ><Icon aria-hidden="true"><component :is="CloseOutline" /></Icon></template
              >
            </Button>
          </template>
          Close
        </n-tooltip>
        <Button
          v-if="editable"
          size="small"
          variant="quiet"
          icon-only
          :aria-label="`Edit ${person.display_name}`"
          :disabled="locked || loading"
          @click="emit('edit')"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="CreateOutline" /></Icon></template
          >
        </Button>
        <Button
          v-if="mobile"
          size="small"
          variant="quiet"
          icon-only
          aria-label="Open profile"
          :to="`/people/${person.id}`"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="OpenOutline" /></Icon></template
          >
        </Button>
      </div>
    </header>

    <div
      v-if="conflicts.length || person.living || person.sourced === false"
      class="fam-chip-row fam-panel__chips"
    >
      <ToneChip v-for="text in conflicts" :key="text" compact color="var(--fam-conflict)">
        <template #leading
          ><Icon aria-hidden="true"><component :is="AlertCircle" /></Icon></template
        >
        {{ text }}
      </ToneChip>
      <ToneChip v-if="person.living" compact dot color="var(--fam-living)">Living</ToneChip>
      <ProofChip v-if="person.sourced === false" state="unconfirmed" />
    </div>

    <!-- The chain of a path drawn on the tree. -->
    <slot name="path" />
    <!-- Research mode: the person's suggestions. -->
    <div v-if="$slots.research" class="fam-panel__research"><slot name="research" /></div>

    <div v-if="editable" class="fam-panel__quick">
      <button
        v-for="item in quickAdd"
        :key="item.relation"
        type="button"
        class="fam-panel__add"
        :aria-label="`Add ${item.label.toLowerCase()} of ${person.display_name}`"
        :disabled="locked"
        @click="emit('add', item.relation)"
      >
        <Icon aria-hidden="true" :size="16"><component :is="item.icon" /></Icon>
        <span>{{ item.label }}</span>
      </button>
    </div>

    <template v-if="!mobile || expanded">
      <SectionHeader
        title="Relatives"
        :hint="loading || mobile ? '' : String(relatives.length)"
        size="sm"
        class="fam-panel__section"
      >
        <template v-if="editable && families.length" #actions>
          <Button
            v-if="families.length === 1"
            size="small"
            variant="quiet"
            :disabled="locked"
            @click="emit('editFamily', families[0]!.familyId)"
            >Edit family</Button
          >
          <ActionMenu
            v-else
            v-model:show="menuOpen"
            :options="familyMenu"
            aria-label="Edit which family"
            :disabled="locked"
            @select="(key) => emit('editFamily', String(key))"
          >
            <template #trigger>
              <Button size="small" variant="quiet" aria-haspopup="menu"> Edit family… </Button>
            </template>
          </ActionMenu>
        </template>
      </SectionHeader>
      <div class="fam-panel__rows">
        <p v-if="loading && failed" class="fam-panel__note">Relatives could not be loaded.</p>
        <p v-else-if="loading" class="fam-panel__note">Loading relatives…</p>
        <p v-else-if="!relatives.length" class="fam-panel__note">No relatives recorded yet.</p>
        <Row
          v-for="line in relatives"
          :key="`${line.person.id}-${line.role}`"
          :to="`/people/${line.person.id}`"
          @activate="select($event, line.person.id)"
        >
          <template #leading
            ><Portrait :id="line.person.id" :url="line.person.portrait_url" :size="28" /></template
          >
          <span class="fam-row-title fam-ellipsis">{{ shortName(line.person) }}</span>
          <!-- Wraps, never cut: a partner's line carries the marriage and divorce dates. -->
          <span class="fam-row-sub fam-panel__relation">
            {{ line.role
            }}<template v-if="line.detail"> · <DateText :text="line.detail" /></template>
            ·
            <DateText class="fam-years" :text="line.person.lifespan" />
          </span>
          <template v-if="line.person.living" #trailing>
            <span class="fam-living-dot" role="img" aria-label="Living" />
          </template>
        </Row>
      </div>
      <div class="fam-panel__foot">
        <!-- Links: Cmd/Ctrl+click, a middle click or a long press open the profile in a new tab. -->
        <Button variant="primary" size="small" :to="`/people/${person.id}`">Open profile</Button>
        <Button size="small" @click="emit('centre')">
          <template #icon
            ><Icon aria-hidden="true"><component :is="LocateOutline" /></Icon></template
          >
          {{ isFocus ? 'Centre' : 'Centre here' }}
        </Button>
      </div>
    </template>

    <button
      v-if="mobile"
      type="button"
      class="fam-panel__toggle"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    >
      <Icon aria-hidden="true"
        ><component :is="expanded ? ChevronDownOutline : ChevronUpOutline" /></Icon
      >
      {{ expanded ? 'Less' : 'Relatives and more' }}
    </button>
  </aside>
</template>

<style scoped>
.fam-panel {
  position: absolute;
  top: 12px;
  right: 12px;
  /* Over the phone's floating tab bar: TreeView's --tree-foot. */
  bottom: calc(12px + var(--tree-foot, 0px));
  z-index: 2;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  width: 328px;
  padding: 16px;
  border-radius: var(--inator-page-card-radius);
}
.fam-panel--mobile {
  top: auto;
  left: 10px;
  right: 10px;
  bottom: calc(10px + var(--tree-foot, 0px));
  width: auto;
  max-height: calc(100% - 70px - var(--tree-foot, 0px));
  padding: 12px 12px 6px;
}
.fam-panel__head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}
.fam-panel__title {
  flex: 1 1 auto;
  min-width: 0;
}
.fam-panel__actions {
  display: flex;
  flex: none;
  flex-direction: column;
  margin: -4px -4px 0 0;
}
.fam-panel--mobile .fam-panel__actions {
  flex-direction: row;
  gap: 12px;
  margin: 0;
}
.fam-panel__name {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.25;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.fam-panel__kin {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  margin-top: 3px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--color-text-strong);
}
.fam-panel__other {
  margin-top: 2px;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--color-text-muted);
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-panel__life {
  margin-top: 4px;
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--color-text-muted);
}
/* On a phone, birth and death keep two lines each until the card is expanded. */
.fam-panel--mobile:not(.fam-panel--expanded) .fam-panel__vital {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.fam-panel__relation {
  display: block;
}
.fam-panel__chips {
  margin-top: 10px;
}
.fam-panel__quick {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  margin-top: 12px;
}
.fam-panel__add {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 8px 2px 7px;
  font: inherit;
  font-size: 11.5px;
  color: var(--color-text-muted);
  background: transparent;
  border: 1px dashed var(--color-border-strong);
  border-radius: 9px;
  cursor: pointer;
}
.fam-panel__add:hover,
.fam-panel__add:focus-visible {
  color: var(--color-text-strong);
  background: var(--color-brand-soft);
  border-color: var(--color-brand);
}
.fam-panel--mobile .fam-panel__add {
  flex-direction: row;
  justify-content: center;
  padding: 7px 2px;
}
/* The suggestion rows bleed 6px to each side (their hover fill, as in Relatives). A box that
 * scrolls one way clips and scrolls the other too, so the bleed sits in its own padding:
 * without it the rows overflowed sideways, a horizontal scrollbar took the height and a
 * vertical one followed though everything fitted. Up to its cap the block keeps its height:
 * the Relatives list gives way first (`.fam-panel__rows`). */
.fam-panel__research {
  flex: 0 1 auto;
  min-height: 0;
  max-height: 45%;
  margin: 12px -6px 0;
  padding: 0 6px;
  overflow-y: auto;
}
.fam-panel--mobile .fam-panel__research {
  max-height: 34vh;
}
.fam-panel__section {
  margin-top: 16px;
}
/* A short panel takes its shortage from this list (it scrolls anyway): beside its huge shrink
 * weight the research block's share is far below a pixel, until this list is down to nothing
 * and the block alone shrinks. (A weight under 1 on the block instead would leave it unable to
 * shrink then: a lone factor below 1 only gets that fraction of the shortage.) */
.fam-panel__rows {
  flex: 1 1000000 auto;
  min-height: 0;
  margin: 4px -6px 0;
  overflow-y: auto;
}
.fam-panel__note {
  margin: 8px 6px;
  font-size: 12.5px;
  color: var(--color-text-dim);
}
.fam-panel__foot {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}
.fam-panel__foot > :first-child {
  flex: 1 1 auto;
}
.fam-panel__toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  margin-top: 6px;
  padding: 6px 0 4px;
  font: inherit;
  font-size: 12px;
  color: var(--color-text-dim);
  background: transparent;
  border: 0;
  cursor: pointer;
}
</style>
