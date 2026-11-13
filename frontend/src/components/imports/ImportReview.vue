<script setup lang="ts">
import { SectionHeader } from '@inator/ui-kit'
import { Icon } from '@inator/ui-kit/v2'
import { computed } from 'vue'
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
  Field,
  Select,
  FormStack,
  MetricCard,
  MetricGrid,
  Card,
  CardContent,
  CardHeader,
  Button,
  ToneChip,
} from '@inator/ui-kit/v2'
import type { ChildRelation, ImportRecord } from '../../api/contracts'
import RelationChoice from '../RelationChoice.vue'
import {
  ENCODING_LABELS,
  otherWarnings,
  relationKey,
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
  /** The claims picked where the file's families disagree, by `relationKey`. */
  relations: Record<string, ChildRelation>
}>()
const emit = defineEmits<{
  encoding: [value: string | null]
  replace: []
  relation: [key: string, value: ChildRelation]
}>()

const preview = computed(() => props.job.preview!)
const disagreements = computed(() => preview.value.relation_conflicts ?? [])
const file = computed(() => preview.value.file)

const encodingOptions = computed(() => [
  { label: 'Detect automatically', value: '' },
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
      text: 'The same name in any script and a birth within two years of someone already in the archive (or in the file twice: such a birth, or the same parents), as Research suggests duplicates. They import as separate people; merge them later.',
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
      title: n(p.living.count, 'person possibly living', 'people possibly living'),
      text: 'Counted from their own dates only: no death on record and no birth over 110 years ago. Once imported, the archive decides "living" from the whole family, as for everyone else.',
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
  const local = warningCount(p, 'date_local_form')
  if (local) {
    found.push({
      key: 'local-dates',
      icon: TimeOutline,
      tone: 'neutral',
      title: n(local, 'date in a local form', 'dates in a local form'),
      text: 'Written as people write them (07.07.2012, 7 липня 2012 р.), not as GEDCOM dates. Each is read as that date and keeps the original text as its phrase: check the examples.',
      examples: warningExamples(p, 'date_local_form'),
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
  // People, families, events and sources are the metrics above.
  return [
    { label: 'Possibly living', value: String(preview.value.living.count), note: 'own dates' },
    { label: 'Citations', value: String(c.citations), note: '' },
    { label: 'Repositories', value: String(c.repositories), note: '' },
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
      <Card
        ><CardContent padding="even">
          <div class="import-file">
            <span class="import-file__icon" aria-hidden="true">
              <Icon aria-hidden="true" :size="22"><component :is="DocumentTextOutline" /></Icon>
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
            <Button variant="soft" size="small" :disabled="busy" @click="emit('replace')"
              >Replace</Button
            >
          </div>
          <MetricGrid :columns="2" class="import-file__metrics">
            <MetricCard label="People" :value="preview.counts.people" tone="brand" />
            <MetricCard label="Families" :value="preview.counts.families" />
            <MetricCard label="Events" :value="preview.counts.events" />
            <MetricCard label="Sources" :value="preview.counts.sources" />
          </MetricGrid>
          <div class="import-encoding">
            <Field label="Character set" :hint="encodingNote" surface>
              <Select
                aria-label="Character set"
                :model-value="encodingValue"
                :options="encodingOptions"
                :disabled="busy"
                @update:model-value="(value: string | number | null) => emit('encoding', value ? String(value) : null)"
              />
            </Field>
          </div>
        </CardContent></Card
      >

      <Card v-if="disagreements.length"
        ><CardHeader
          title="Families that disagree"
          :hint="`${n(disagreements.length, 'choice')} · pick what to keep`"
        /><CardContent padding="even">
          <p class="import-disagree__intro">
            The file has two families of the same couple; they become one. They say different things
            about how a child belongs to a parent. The first family's answer is chosen.
          </p>
          <FormStack>
            <RelationChoice
              v-for="row in disagreements"
              :key="relationKey(row)"
              :child="row.child_name"
              :parent="row.parent_name"
              :claims="row.claims"
              :disabled="busy"
              :model-value="relations[relationKey(row)] ?? row.chosen"
              @update:model-value="(value: ChildRelation) => emit('relation', relationKey(row), value)"
            />
          </FormStack>
        </CardContent></Card
      >

      <Card
        ><CardContent padding="even">
          <!-- v2 CardHeader clips this title at 360px beside the complete hint; keep the readable root header. -->
          <SectionHeader
            size="sm"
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
                <Icon aria-hidden="true" :size="17"><component :is="item.icon" /></Icon>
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
        </CardContent></Card
      >
    </div>

    <div class="fam-stack">
      <Card
        ><CardHeader title="After import" />
        <CardContent padding="even">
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
        </CardContent></Card
      >
    </div>
  </div>
</template>

<style scoped>
.import-disagree__intro {
  margin: 0 0 12px;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.45;
}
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
  background: var(--color-surface-2);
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
  border-top: 1px solid var(--color-divider);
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
  background: var(--color-surface-2);
  color: var(--color-text-muted);
}
.import-review__icon--warning {
  color: var(--color-warning, #fbbf24);
}
.import-review__icon--danger {
  color: var(--color-danger, #ff8fa1);
}
.import-review__icon--info {
  color: var(--color-info, #7dd3fc);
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
  font-family: 'JetBrains Mono', ui-monospace, Menlo, monospace;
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
