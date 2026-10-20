<script setup lang="ts">
import { computed } from 'vue'
import { NIcon } from 'naive-ui'
import {
  AlertCircleOutline,
  CopyOutline,
  DocumentTextOutline,
  ImagesOutline,
  LinkOutline,
  LocationOutline,
  PeopleOutline,
  PricetagOutline,
  TimeOutline,
  WarningOutline,
} from '@vicons/ionicons5'
import {
  FormField,
  FormSelect,
  MetricCard,
  MetricGrid,
  PageCard,
  SectionHeader,
  SoftButton,
  ToneChip,
} from '@inator/ui-kit'
import type { ImportRecord } from '../../api/contracts'
import {
  ENCODING_LABELS,
  otherWarnings,
  warningCount,
  warningExamples,
  warningLabel,
} from '../../lib/imports'
import { formatBytes } from '../../lib/media'
import { count } from '../../lib/people'

const n = (value: number, one: string, many = `${one}s`) => count(value, one, many)

const props = defineProps<{
  job: ImportRecord
  busy: boolean
}>()
const emit = defineEmits<{
  encoding: [value: string | null]
  replace: []
}>()

const preview = computed(() => props.job.preview!)
const file = computed(() => preview.value.file)

const encodingOptions = computed(() => [
  { label: `Detected: ${file.value.encoding_label}`, value: '' },
  ...preview.value.encodings.map((value) => ({ label: ENCODING_LABELS[value] ?? value, value })),
])
const encodingValue = computed(() => props.job.encoding ?? '')

const encodingNote = computed(() => {
  const declared = file.value.declared_charset
  if (props.job.encoding) return `Read as ${file.value.encoding_label}, chosen by you.`
  if (file.value.encoding_reason === 'bom')
    return `${file.value.encoding_label}, from the byte-order mark.`
  if (file.value.encoding_reason === 'detected' && declared)
    return `The file says ${declared}, but its bytes are ${file.value.encoding_label}.`
  if (declared) return `${file.value.encoding_label}, as the file declares (CHAR ${declared}).`
  return `${file.value.encoding_label}; the file declares no character set.`
})

interface ReviewItem {
  key: string
  icon: typeof ImagesOutline
  tone: 'warning' | 'danger' | 'info' | 'neutral'
  title: string
  text: string
  examples: string[]
}

const items = computed<ReviewItem[]>(() => {
  const p = preview.value
  const found: ReviewItem[] = []
  if (p.media.missing) {
    found.push({
      key: 'media',
      icon: ImagesOutline,
      tone: 'warning',
      title: `${p.media.missing} of ${p.counts.media_files} media files are missing`,
      text:
        (p.media.too_large
          ? `${n(p.media.too_large, 'is', 'are')} larger than the archive takes. `
          : '') +
        'The file links them by path. They import as placeholders that keep the path; upload the files or a ZIP after the import to attach them.',
      examples: p.media.missing_examples,
    })
  }
  if (p.duplicates.count) {
    found.push({
      key: 'duplicates',
      icon: CopyOutline,
      tone: 'warning',
      title: n(p.duplicates.count, 'possible duplicate'),
      text: 'Same name and birth year as someone already in the archive (or twice in the file). They import as separate people; merge them later.',
      examples: p.duplicates.examples,
    })
  }
  if (p.conflicts.count) {
    found.push({
      key: 'conflicts',
      icon: AlertCircleOutline,
      tone: 'danger',
      title: n(p.conflicts.count, 'date conflict'),
      text: 'Two records disagree, e.g. a birth in 1921 and in 1923. Both claims are kept; the first one is preferred and the fact is marked as conflicting.',
      examples: p.conflicts.examples,
    })
  }
  if (p.places.distinct) {
    found.push({
      key: 'places',
      icon: LocationOutline,
      tone: 'info',
      title: `${n(p.places.distinct, 'place name')}: ${p.places.matched} matched, ${p.places.new} new`,
      text: `${n(p.places.places_to_create, 'place')} will be created as a chain (village → district → region). The wording of each record is kept on its event.`,
      examples: [
        ...p.places.matched_examples.map((text) => `${text} — matched`),
        ...p.places.new_examples,
      ],
    })
  }
  if (p.living.count) {
    found.push({
      key: 'living',
      icon: PeopleOutline,
      tone: 'neutral',
      title: n(p.living.count, 'living person', 'living people'),
      text: 'No death on record and born within 110 years. The archive decides "living" from the records, as for everyone else.',
      examples: p.living.examples,
    })
  }
  const phrases = warningCount(p, 'date_as_phrase')
  if (phrases) {
    found.push({
      key: 'phrases',
      icon: TimeOutline,
      tone: 'neutral',
      title: n(phrases, 'date kept as written', 'dates kept as written'),
      text: 'Not a GEDCOM date (a dual year, another calendar, free text). Each is kept word for word as the date’s phrase.',
      examples: warningExamples(p, 'date_as_phrase'),
    })
  }
  const broken = warningCount(p, 'broken_pointer')
  if (broken) {
    found.push({
      key: 'broken',
      icon: LinkOutline,
      tone: 'warning',
      title: n(broken, 'broken link'),
      text: 'Pointers to records that are not in the file. They are left out.',
      examples: warningExamples(p, 'broken_pointer'),
    })
  }
  if (p.custom_tag_total) {
    found.push({
      key: 'tags',
      icon: PricetagOutline,
      tone: 'neutral',
      title: `${n(p.custom_tags.length, 'custom tag')} kept (${p.custom_tag_total} lines)`,
      text: 'Lines the archive has no field for are kept with their record, exactly as written, and the export writes them back.',
      examples: p.custom_tags.slice(0, 8).map((tag) => `${tag.tag} ×${tag.count}`),
    })
  }
  for (const warning of otherWarnings(p)) {
    found.push({
      key: warning.code,
      icon: WarningOutline,
      tone: 'neutral',
      title: `${warning.count} ${warningLabel(warning.code)}`,
      text: '',
      examples: warning.examples,
    })
  }
  return found
})

const after = computed(() => {
  const c = preview.value.counts
  return [
    {
      label: 'People',
      value: String(c.people),
      note: preview.value.living.count ? `${preview.value.living.count} living` : '',
    },
    { label: 'Families', value: String(c.families), note: '' },
    {
      label: 'Events',
      value: String(c.events),
      note: preview.value.conflicts.count ? `${preview.value.conflicts.count} conflicting` : '',
    },
    {
      label: 'Sources',
      value: String(c.sources),
      note: c.citations ? `${c.citations} citations` : '',
    },
    { label: 'Places', value: String(preview.value.places.places_to_create), note: 'new' },
    {
      label: 'Media',
      value: String(preview.value.media.present),
      note: preview.value.media.missing ? n(preview.value.media.missing, 'placeholder') : '',
    },
  ]
})
</script>

<template>
  <div class="fam-grid fam-grid--main">
    <div class="fam-stack">
      <PageCard>
        <div class="import-file">
          <span class="import-file__icon" aria-hidden="true">
            <n-icon :component="DocumentTextOutline" :size="22" />
          </span>
          <div class="import-file__copy">
            <div class="import-file__name fam-ellipsis">{{ job.file_name }}</div>
            <div class="fam-chip-row">
              <ToneChip v-if="file.gedcom_version" compact
                >GEDCOM {{ file.gedcom_version }}</ToneChip
              >
              <ToneChip v-if="file.program" compact>
                {{ file.program }}{{ file.program_version ? ` ${file.program_version}` : '' }}
              </ToneChip>
              <ToneChip compact>{{ formatBytes(job.size_bytes) }}</ToneChip>
              <ToneChip compact>{{ file.encoding_label }}</ToneChip>
              <ToneChip v-if="file.is_zip" compact tone="info"
                >ZIP · {{ file.gedcom_name }}</ToneChip
              >
            </div>
          </div>
          <SoftButton size="small" :disabled="busy" @click="emit('replace')">Replace</SoftButton>
        </div>
        <MetricGrid :columns="4" :mobile-columns="2" class="import-file__metrics">
          <MetricCard label="People" :value="preview.counts.people" tone="brand" />
          <MetricCard label="Families" :value="preview.counts.families" />
          <MetricCard label="Events" :value="preview.counts.events" />
          <MetricCard label="Sources" :value="preview.counts.sources" />
        </MetricGrid>
        <div class="import-encoding">
          <FormField label="Character set" :hint="encodingNote" surface>
            <FormSelect
              :value="encodingValue"
              :options="encodingOptions"
              :disabled="busy"
              @update:value="(value: string | number | null) => emit('encoding', value ? String(value) : null)"
            />
          </FormField>
        </div>
      </PageCard>

      <PageCard>
        <SectionHeader
          title="To review"
          :hint="items.length ? `${n(items.length, 'item')} · none blocks the import` : 'Nothing to review'"
        />
        <ul class="import-review">
          <li v-for="item in items" :key="item.key" class="import-review__item">
            <span
              class="import-review__icon"
              :class="`import-review__icon--${item.tone}`"
              aria-hidden="true"
            >
              <n-icon :component="item.icon" :size="17" />
            </span>
            <div class="import-review__copy">
              <div class="import-review__title">{{ item.title }}</div>
              <p v-if="item.text" class="import-review__text">{{ item.text }}</p>
              <ul v-if="item.examples.length" class="import-review__examples">
                <li v-for="example in item.examples" :key="example" class="fam-ellipsis">{{
                  example
                }}</li>
              </ul>
            </div>
          </li>
        </ul>
      </PageCard>
    </div>

    <div class="fam-stack">
      <PageCard>
        <SectionHeader title="After import" />
        <dl class="import-after">
          <template v-for="row in after" :key="row.label">
            <dt>{{ row.label }}</dt>
            <dd>
              {{ row.value
              }}<span v-if="row.note" class="import-after__note"> · {{ row.note }}</span>
            </dd>
          </template>
        </dl>
        <p class="import-after__notice">
          Everything is added to this archive as new records, listed under this file in the import
          history: one “Undo this import” removes it all again.
        </p>
        <slot name="action" />
      </PageCard>
    </div>
  </div>
</template>

<style scoped>
.import-file {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}
.import-file__icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background: var(--color-surface-3, rgba(255, 255, 255, 0.06));
  color: var(--color-brand, #8b9cff);
}
.import-file > :last-child {
  flex: 0 0 auto;
}
.import-file__copy {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.import-file__name {
  font-size: 16px;
  font-weight: 600;
  color: var(--color-text-strong);
}
.import-file__metrics {
  margin-top: 16px;
}
.import-encoding {
  margin-top: 14px;
}
.import-review {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
}
.import-review__item {
  display: flex;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--color-border-subtle, rgba(255, 255, 255, 0.06));
}
.import-review__item:first-child {
  border-top: 0;
}
.import-review__icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--color-surface-3, rgba(255, 255, 255, 0.06));
  color: var(--color-text-muted);
}
.import-review__icon--warning {
  color: var(--color-warning, #e6b450);
}
.import-review__icon--danger {
  color: var(--color-danger, #f07178);
}
.import-review__icon--info {
  color: var(--color-info, #73b8ff);
}
.import-review__copy {
  min-width: 0;
  flex: 1 1 auto;
}
.import-review__title {
  font-size: 14px;
  font-weight: 500;
  color: var(--color-text-strong);
}
.import-review__text {
  margin: 3px 0 0;
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--color-text-muted);
}
.import-review__examples {
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 11.5px;
  color: var(--color-text-dim);
}
.import-after {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 8px 20px;
  margin: 8px 0 0;
  font-size: 14px;
}
.import-after dt {
  color: var(--color-text-muted);
}
.import-after dd {
  margin: 0;
  color: var(--color-text-strong);
  font-variant-numeric: tabular-nums;
}
.import-after__note {
  color: var(--color-text-dim);
}
.import-after__notice {
  margin: 16px 0;
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--color-text-muted);
}
</style>
