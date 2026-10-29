<script setup lang="ts">
import SourceBadge from '../../components/SourceBadge.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon, NSelect } from 'naive-ui'
import { AddOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  AutoLoadMore,
  EmptyState,
  FilterField,
  FilterToolbar,
  firstQueryValue,
  LoadFailure,
  InteractiveRow,
  LoadingState,
  PageCard,
  PageHeader,
  PageShell,
  ResponsivePageAction,
  SelectChip,
  useCursorPager,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { SourceRecord, SourceSort, SourceSummary } from '../../api/contracts'
import SourceDrawer from '../../components/SourceDrawer.vue'
import { count } from '../../lib/people'
import {
  repositoryShort,
  SOURCE_KINDS,
  type SourceKind,
  sourceKindIcon,
  sourceKindLabel,
} from '../../lib/sources'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

const route = useRoute()
const router = useRouter()

const SORTS: readonly string[] = ['title', 'recently_cited', 'most_cited']
const KINDS: readonly string[] = SOURCE_KINDS.map((kind) => kind.value)
const pick = <T extends string>(
  value: string | null | undefined,
  allowed: readonly string[],
  fallback: T,
): T => (value && allowed.includes(value) ? (value as T) : fallback)

// Search, filter and sort live in the address, so back / forward and links keep them.
const fromAddress = () => ({
  q: firstQueryValue(route.query.q) ?? '',
  kind: pick<'' | SourceKind>(firstQueryValue(route.query.kind), KINDS, ''),
  sort: pick<SourceSort>(firstQueryValue(route.query.sort), SORTS, 'title'),
})
const initial = fromAddress()
const query = ref(initial.q)
const kind = ref(initial.kind)
const sort = ref(initial.sort)
const filtersOpen = ref(false)
const adding = ref(false)

const kindOptions = [
  { value: '', label: 'Any kind' },
  ...SOURCE_KINDS.map((item) => ({ value: item.value, label: item.label })),
]
const sortOptions: { value: SourceSort; label: string }[] = [
  { value: 'title', label: 'Title' },
  { value: 'recently_cited', label: 'Recently cited' },
  { value: 'most_cited', label: 'Most cited' },
]

const activeFilters = computed(() => (kind.value ? 1 : 0))
const filtered = computed(() => !!query.value.trim() || activeFilters.value > 0)

const pager = useCursorPager<SourceSummary>({
  fetchPage: (cursor, { signal }) =>
    api.sources(
      {
        q: query.value.trim() || undefined,
        kind: kind.value || undefined,
        sort: sort.value,
        limit: 50,
        cursor: cursor ?? undefined,
      },
      { signal },
    ),
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'Sources could not be loaded' : 'More sources could not be loaded',
    ),
})
const { items, loading, loadError, total } = pager

function reload() {
  void router.replace({
    query: {
      q: query.value.trim() || undefined,
      kind: kind.value || undefined,
      sort: sort.value === 'title' ? undefined : sort.value,
    },
  })
  void pager.reset()
}

let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(reload, 250)
})
watch([kind, sort], reload)
// The address can change under the page (the menu, back / forward): follow it. Values
// equal to the current ones change nothing, so this view's own replace does not loop.
watch(
  () => route.query,
  () => {
    const next = fromAddress()
    if (next.q.trim() !== query.value.trim()) query.value = next.q
    kind.value = next.kind
    sort.value = next.sort
  },
)

const subtitle = computed(() => {
  if (total.value === null || total.value === undefined) return ''
  return filtered.value
    ? count(total.value, 'match', 'matches')
    : count(total.value, 'source', 'sources')
})

function where(source: SourceSummary): string {
  return [source.call_number, repositoryShort(source.repository)].filter(Boolean).join(' · ')
}

function rowLabel(source: SourceSummary): string {
  return `${source.label}, ${source.title}, ${count(source.citations, 'citation', 'citations')}`
}

function added(source: SourceRecord) {
  void router.push(`/sources/${source.id}`)
}

onMounted(() => void pager.reset())
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader title="Sources" :subtitle="subtitle">
      <template #mobile-actions>
        <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort sources" />
      </template>
      <template #actions>
        <ResponsivePageAction
          label="Add source"
          :floating-hidden="adding"
          :disabled="archive.active"
          @click="adding = true"
        >
          <template #icon
            ><n-icon aria-hidden="true"><AddOutline /></n-icon></template
          >
        </ResponsivePageAction>
      </template>
    </PageHeader>

    <div class="fam-stack">
      <PageCard compact>
        <FilterToolbar
          v-model:search="query"
          v-model:show-filters="filtersOpen"
          search-placeholder="Search titles, authors, call numbers, archives…"
          search-aria-label="Search sources"
          :search-input-props="{ enterkeyhint: 'search', autocomplete: 'off' }"
          :active-count="activeFilters"
          @reset="kind = ''"
        >
          <FilterField label="Kind">
            <n-select v-model:value="kind" :options="kindOptions" />
          </FilterField>
          <template #trailing>
            <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort sources" />
          </template>
        </FilterToolbar>
      </PageCard>

      <LoadFailure
        v-if="loadError"
        :message="loadError"
        :retrying="loading"
        @retry="pager.reset()"
      />
      <LoadingState v-if="loading && !items.length" label="Loading sources…" />
      <PageCard v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="filtered"
          title="No sources match"
          description="Try another word or script, or clear the kind."
          size="compact"
        />
        <EmptyState
          v-else
          title="No sources yet"
          description="Metric books, certificates, letters, interviews: add the records your facts come from."
        >
          <template #actions
            ><ActionButton :disabled="archive.active" @click="adding = true"
              >Add source</ActionButton
            ></template
          >
        </EmptyState>
      </PageCard>
      <PageCard v-else flush>
        <InteractiveRow
          v-for="(source, index) in items"
          :key="source.id"
          :last="index === items.length - 1"
          :aria-label="rowLabel(source)"
          :to="`/sources/${source.id}`"
        >
          <template #leading>
            <span
              class="fam-sources__icon"
              role="img"
              :aria-label="sourceKindLabel(source.kind)"
              :title="sourceKindLabel(source.kind)"
            >
              <n-icon aria-hidden="true" :component="sourceKindIcon(source.kind)" size="18" />
            </span>
          </template>
          <span class="fam-sources__title">
            <SourceBadge class="fam-sources__label" :source="source" :link="false" />
            {{ source.title }}
          </span>
          <span v-if="where(source)" class="fam-row-sub fam-ellipsis">{{ where(source) }}</span>
          <template #trailing>
            <span class="fam-sources__count">{{
              count(source.citations, 'citation', 'citations')
            }}</span>
          </template>
        </InteractiveRow>
      </PageCard>
      <AutoLoadMore :pager="pager" />
    </div>

    <SourceDrawer v-model:show="adding" @saved="added" />
  </PageShell>
</template>

<style scoped>
.fam-sources__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 10px;
}
.fam-sources__title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.fam-sources__label {
  margin-right: 4px;
  vertical-align: 1px;
}
.fam-sources__count {
  font-size: 12px;
  color: var(--color-text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
