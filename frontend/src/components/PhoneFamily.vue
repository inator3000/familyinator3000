<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { Tree, TreePerson } from '../api/contracts'
import { givenName, nodeSurname, nodeYears, surnameUnknown } from '../lib/people'
import { phoneFamily } from '../lib/phoneFamily'

// The family diagram on a phone: the person, parents, grandparents and children only, in cards
// whose names read at 11 px and more; a tap opens that person's page, as in the mini tree
// (Misaka 19570; FamilyDiagram's button opens the full tree). Two columns, father's side left:
// each parent under their own two parents. The desktop keeps the scaled tree (TreeCanvas
// mode="mini").
const props = withDefaults(
  defineProps<{
    tree: Pick<Tree, 'people' | 'families' | 'focus_id'>
    /** Whether the person in the middle is a link: not on their own page. */
    selfLink?: boolean
  }>(),
  { selfLink: true },
)

const family = computed(() => phoneFamily(props.tree))
const hasParents = computed(() => !!family.value?.parents.some((parent) => parent.person))
const hasGrandparents = computed(
  () => !!family.value?.parents.some((parent) => parent.parents.some(Boolean)),
)

const label = (person: TreePerson) => `${person.display_name}, ${person.lifespan}`
const to = (person: TreePerson) => `/people/${person.id}`
</script>

<template>
  <div v-if="family" class="fam-phone-family">
    <template v-if="hasGrandparents">
      <div class="fam-phone-family__caption">Grandparents</div>
      <div class="fam-phone-family__row">
        <div v-for="(parent, side) in family.parents" :key="side" class="fam-phone-family__pair">
          <template v-for="slot in parent.parents" :key="slot?.id">
            <RouterLink v-if="slot" class="fam-phone-card" :to="to(slot)" :aria-label="label(slot)">
              <span class="fam-phone-card__given">{{ givenName(slot) }}</span>
              <span
                class="fam-phone-card__surname"
                :class="{ 'fam-phone-card__surname--unknown': surnameUnknown(slot) }"
                >{{
                  nodeSurname(slot)
                }}</span
              >
              <span class="fam-phone-card__years">{{ nodeYears(slot.lifespan) }}</span>
            </RouterLink>
          </template>
        </div>
      </div>
    </template>
    <template v-if="hasParents">
      <div class="fam-phone-family__caption">Parents</div>
      <div class="fam-phone-family__row">
        <template v-for="(parent, side) in family.parents" :key="side">
          <RouterLink
            v-if="parent.person"
            class="fam-phone-card"
            :to="to(parent.person)"
            :aria-label="label(parent.person)"
          >
            <span class="fam-phone-card__given">{{ givenName(parent.person) }}</span>
            <span
              class="fam-phone-card__surname"
              :class="{ 'fam-phone-card__surname--unknown': surnameUnknown(parent.person) }"
              >{{
                nodeSurname(parent.person)
              }}</span
            >
            <span class="fam-phone-card__years">{{ nodeYears(parent.person.lifespan) }}</span>
          </RouterLink>
          <span v-else />
        </template>
      </div>
    </template>
    <div class="fam-phone-family__row">
      <component
        :is="selfLink ? RouterLink : 'div'"
        class="fam-phone-card fam-phone-card--self"
        v-bind="selfLink ? { to: to(family.person), 'aria-label': label(family.person) } : {}"
        aria-current="true"
      >
        <span class="fam-phone-card__given">{{ givenName(family.person) }}</span>
        <span
          class="fam-phone-card__surname"
          :class="{ 'fam-phone-card__surname--unknown': surnameUnknown(family.person) }"
          >{{
            nodeSurname(family.person)
          }}</span
        >
        <span class="fam-phone-card__years">{{ nodeYears(family.person.lifespan) }}</span>
      </component>
    </div>
    <template v-if="family.children.length">
      <div class="fam-phone-family__caption">Children</div>
      <div class="fam-phone-family__row">
        <RouterLink
          v-for="child in family.children"
          :key="child.id"
          class="fam-phone-card"
          :to="to(child)"
          :aria-label="label(child)"
        >
          <span class="fam-phone-card__given">{{ givenName(child) }}</span>
          <span
            class="fam-phone-card__surname"
            :class="{ 'fam-phone-card__surname--unknown': surnameUnknown(child) }"
            >{{
              nodeSurname(child)
            }}</span
          >
          <span class="fam-phone-card__years">{{ nodeYears(child.lifespan) }}</span>
        </RouterLink>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* Two columns; names wrap at spaces and hyphens rather than being cut. */
.fam-phone-family {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.fam-phone-family__caption {
  margin-top: 2px;
  font-size: 11px;
  color: var(--color-text-muted);
}
.fam-phone-family__row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.fam-phone-family__pair {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.fam-phone-card {
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  min-width: 0;
  min-height: 44px;
  padding: 6px 8px;
  overflow-wrap: break-word;
  line-height: 1.25;
  color: var(--color-text-strong);
  text-decoration: none;
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  border-radius: 8px;
}
/* The person in the middle, one column wide. */
.fam-phone-card--self {
  grid-column: 1 / -1;
  justify-self: center;
  width: calc(50% - 3px);
  border-color: var(--color-brand);
  box-shadow: 0 0 0 1px var(--color-brand);
}
.fam-phone-card:focus-visible {
  outline: 2px solid color-mix(in srgb, var(--color-brand) 55%, transparent);
  outline-offset: 2px;
}
.fam-phone-card__given {
  font-size: 12.5px;
  font-weight: 600;
}
.fam-phone-card__surname {
  font-size: 11.5px;
  font-weight: 500;
}
.fam-phone-card__surname--unknown {
  font-weight: 400;
  color: var(--color-text-muted);
}
.fam-phone-card__years {
  margin-top: 2px;
  font-size: 11px;
  color: var(--color-text-dim);
  font-variant-numeric: tabular-nums;
}
</style>
