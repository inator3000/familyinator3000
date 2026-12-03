<script setup lang="ts">
// «Suggest from Home person»: the Home person's parents, partners, children, siblings,
// grandparents and grandchildren not in the Close family yet, every one ticked. Nothing is
// added until Add; nothing is ever added by itself.
import { computed, ref, watch } from 'vue'
import {
  Button,
  Checkbox,
  EmptyState,
  Icon,
  InlineNotice,
  Loading,
  Modal,
  ModalFooter,
  requestFailureMessage,
} from '@inator/ui-kit/v2'
import { Heart } from '@vicons/ionicons5'
import { api } from '../api/client'
import type { CloseFamily, CloseSuggestion } from '../api/contracts'
import { count } from '../lib/people'

const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ added: [family: CloseFamily] }>()

const loading = ref(false)
const failure = ref('')
const home = ref<string | null>(null)
const items = ref<CloseSuggestion[]>([])
const picked = ref<Record<string, boolean>>({})
const adding = ref(false)
const addFailure = ref('')

const chosen = computed(() => items.value.filter((item) => picked.value[item.person.id]))

async function load() {
  loading.value = true
  failure.value = ''
  addFailure.value = ''
  try {
    const answer = await api.closeSuggestions()
    home.value = answer.home?.display_name ?? null
    items.value = answer.items
    picked.value = Object.fromEntries(answer.items.map((item) => [item.person.id, true]))
  } catch (error) {
    failure.value = requestFailureMessage(error, 'Suggestions could not be loaded')
  } finally {
    loading.value = false
  }
}

watch(show, (open) => open && void load(), { immediate: true })

async function add() {
  if (!chosen.value.length) return
  adding.value = true
  addFailure.value = ''
  try {
    const family = await api.addCloseFamily(chosen.value.map((item) => item.person.id))
    emit('added', family)
    show.value = false
  } catch (error) {
    addFailure.value = requestFailureMessage(error, 'Close family could not be changed')
  } finally {
    adding.value = false
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    title="Suggest from Home person"
    :subtitle="home ? `Relatives of ${home}` : undefined"
    size="compact"
    :busy="adding"
  >
    <Loading v-if="loading" label="Loading suggestions…" />
    <InlineNotice v-else-if="failure" tone="error">{{ failure }}</InlineNotice>
    <EmptyState
      v-else-if="!items.length"
      compact
      title="Nobody to suggest"
      :description="
        home
          ? 'Their parents, partners, children, siblings, grandparents and grandchildren are all in your close family, or not in the archive yet.'
          : 'Set your Home person first.'
      "
    />
    <template v-else>
      <p class="fam-close-suggest__lead">
        Parents, partners, children, siblings, grandparents and grandchildren of your Home person.
        Untick anyone you do not want.
      </p>
      <div class="fam-close-suggest__list" role="group" aria-label="Suggested people">
        <Checkbox
          v-for="item in items"
          :key="item.person.id"
          v-model="picked[item.person.id]"
          :description="`${item.relation} · ${item.person.lifespan}`"
          >{{
            item.person.display_name
          }}</Checkbox
        >
      </div>
      <InlineNotice v-if="addFailure" tone="error">{{ addFailure }}</InlineNotice>
    </template>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="adding" @click="show = false">Cancel</Button>
        <Button
          variant="primary"
          :loading="adding"
          :disabled="loading || !chosen.length"
          @click="add"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="Heart" /></Icon></template
          >{{ chosen.length ? `Add ${count(chosen.length, 'person', 'people')}` : 'Add' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-close-suggest__lead {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--color-text-dim);
}
.fam-close-suggest__list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
</style>
