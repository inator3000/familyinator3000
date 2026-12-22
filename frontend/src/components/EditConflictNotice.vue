<script setup lang="ts">
import {
  Button,
  Card,
  CardContent,
  InlineNotice,
  RecordChangedNotice,
  TimeAgo,
  useToast,
} from '@inator3000/ui-kit/v2'
import { computed, nextTick, ref, watch } from 'vue'
import type { EditConflict, KeptPart } from '../lib/editConflict'

/**
 * On top of an edit form: a save refused because the record changed after the form was
 * opened, then, with the newer version loaded, what the user had typed, field by field.
 */
const props = defineProps<{
  conflict: EditConflict
  /** The form holds no typed text to keep (the family editor saves each change at once). */
  plain?: boolean
  disabled?: boolean
}>()

const toast = useToast()
// Only on https (and localhost); elsewhere the text is there to select.
const canCopy = Boolean(globalThis.navigator?.clipboard)

async function copy(part: KeptPart) {
  try {
    await navigator.clipboard.writeText(part.text)
    toast.success(`${part.label} copied`)
  } catch {
    toast.error('Copy failed')
  }
}

const whose = computed(() => {
  const change = props.conflict.loaded
  if (change?.changedByYou) return 'your own save from another tab or device'
  return change?.changedBy ? `${change.changedBy}’s version` : 'the newer version'
})

// The newer version takes the form over: the reader starts at what became of their text.
const list = ref<InstanceType<typeof Card> | null>(null)
watch(
  () => props.conflict.loaded,
  async (loaded) => {
    if (!loaded) return
    await nextTick()
    const card = list.value?.$el as HTMLElement | undefined
    card?.scrollIntoView?.({ block: 'start' })
    card?.focus({ preventScroll: true })
  },
)
</script>

<template>
  <RecordChangedNotice
    :change="conflict.change"
    :loading="conflict.loading"
    @reload="conflict.loadNewer()"
  >
    <template #default="{ change }">
      {{
        change.changedByYou
          ? 'You changed this in another tab or on another device'
          : `Changed by ${change.changedBy ?? 'someone else'}`
      }}<template v-if="change.changedAt">{{ ' ' }}<TimeAgo :value="change.changedAt" /></template>,
      after you opened it.
      {{
        plain
          ? 'Your last change was not saved.'
          : 'Nothing is saved yet. Load the newer version, and what you typed is listed beside it to put back or copy.'
      }}
    </template>
  </RecordChangedNotice>
  <InlineNotice v-if="conflict.failure" tone="error" reveal>{{ conflict.failure }}</InlineNotice>

  <Card
    v-if="conflict.loaded && !plain"
    ref="list"
    class="fam-typed"
    tabindex="-1"
    aria-label="What you typed"
  >
    <CardContent>
      <p class="fam-typed__lead">
        The form shows {{ whose }}.
        {{ conflict.kept.length ? 'What you typed:' : 'It already says what you typed.' }}
      </p>
      <ul v-if="conflict.kept.length" class="fam-typed__list">
        <li v-for="part in conflict.kept" :key="part.key" class="fam-typed__part">
          <span class="fam-typed__label">{{ part.label }}</span>
          <p v-if="part.text" class="fam-typed__text">{{ part.text }}</p>
          <p v-else class="fam-typed__note">{{ part.note ?? 'Cleared' }}</p>
          <div class="fam-typed__actions">
            <!-- One button for both, so the focus stays on it. -->
            <Button
              size="small"
              variant="soft"
              :disabled="disabled"
              :aria-label="`${part.undo ? 'Undo' : 'Put back'}: ${part.label}`"
              @click="part.undo ? conflict.takeOut(part) : conflict.putBack(part)"
              >{{
                part.undo ? 'Undo' : 'Put back'
              }}</Button
            >
            <Button
              v-if="part.text && canCopy"
              size="small"
              variant="quiet"
              :aria-label="`Copy: ${part.label}`"
              @click="copy(part)"
              >Copy</Button
            >
            <span v-if="part.undo" class="fam-typed__done" role="status">In the form</span>
          </div>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>

<style scoped>
.fam-typed {
  scroll-margin-top: 12px;
}
.fam-typed:focus {
  outline: none;
}
.fam-typed__lead,
.fam-typed__text,
.fam-typed__note {
  margin: 0;
  font-size: 13px;
  line-height: 18px;
}
.fam-typed__list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}
.fam-typed__part {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.fam-typed__label,
.fam-typed__note,
.fam-typed__done {
  color: var(--color-text-muted);
  font-size: var(--inator-font-caption);
}
.fam-typed__text {
  max-height: 126px;
  overflow: auto;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  user-select: text;
}
.fam-typed__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
}
</style>
