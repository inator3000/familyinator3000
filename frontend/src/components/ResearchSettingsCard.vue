<script setup lang="ts">
import { api } from '../api/client'
import type { ResearchSettings, SuggestionGroup } from '../api/contracts'
import { SUGGESTION_SWITCHES } from '../lib/research'
import SwitchSettingsCard from './SwitchSettingsCard.vue'

/** Settings → Research suggestions: which research checks the archive makes, the same for
 * every member (Misaka 19471). An off group leaves the person pages, the tree's research mode
 * and the Dashboard's to-do at once. */

const switches = SUGGESTION_SWITCHES.map(({ group, ...item }) => ({ key: group, ...item }))

function onByGroup({ off }: ResearchSettings) {
  return Object.fromEntries(
    SUGGESTION_SWITCHES.map(({ group }) => [group, !off.includes(group)]),
  ) as Record<SuggestionGroup, boolean>
}
</script>

<template>
  <SwitchSettingsCard
    title="Research suggestions"
    intro="The checks behind the person pages' research list, the tree's research mode and the Dashboard's Research to-do. A check that is off suggests nothing to anyone in this archive."
    what="research suggestions"
    unit="checks"
    :switches="switches"
    :read="(signal) => api.researchSettings({ signal }).then(onByGroup)"
    :write="(group, on) => api.updateResearchSettings({ group, on }).then(onByGroup)"
  />
</template>
