<script setup lang="ts">
// What a pin on the map opens: the place's jurisdiction and counts, its first events, people and
// photos (with the places inside it, as its page counts them). The place and its photos load
// apart: a failure of the photos leaves the place's facts, and each failure has «Try again».
import { computed, ref, shallowRef } from 'vue'
import { Eyebrow, LoadFailure, LoadingState, useScopedLoader } from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { MediaSummary, PlaceRecord } from '../api/contracts'
import { eventPath } from '../lib/events'
import { count } from '../lib/people'
import MediaTile from './MediaTile.vue'
import MediaViewer from './MediaViewer.vue'
import Portrait from './Portrait.vue'

const props = defineProps<{ placeId: string }>()

const EVENTS = 3
const PEOPLE = 6
const PHOTOS = 4

const place = shallowRef<PlaceRecord | null>(null)
const photos = shallowRef<MediaSummary[]>([])
const open = ref<number | null>(null)

// Each answers only for the pin still shown: a pin pressed meanwhile wins (the kit's scoped loader).
const {
  loading,
  error: failure,
  load: loadPlace,
} = useScopedLoader({
  scope: () => props.placeId,
  load: (id, { signal }) => api.place(id, { signal }),
  apply: (record) => {
    place.value = record
  },
  reset: () => {
    place.value = null
  },
  resetOn: 'scope',
  errorMessage: (error) => requestFailureMessage(error, 'This place could not be loaded'),
})
const {
  loading: photosLoading,
  error: photosFailure,
  load: loadPhotos,
} = useScopedLoader({
  scope: () => props.placeId,
  load: (id, { signal }) =>
    api.media({ place_id: id, place_inside: true, kind: 'photo', limit: 50 }, { signal }),
  apply: (media) => {
    photos.value = media.items
  },
  reset: () => {
    photos.value = []
  },
  resetOn: 'scope',
  errorMessage: (error) => requestFailureMessage(error, 'The photos could not be loaded'),
})

const events = computed(() => place.value?.events_here.slice(0, EVENTS) ?? [])
const people = computed(() => place.value?.people_here.map((row) => row.person) ?? [])
/** Where it lies today: its jurisdiction, else what kind of place it is. */
const where = computed(() => {
  const record = place.value
  if (!record) return ''
  const inside = record.full_name.slice(record.name.length).replace(/^,\s*/, '')
  return inside || record.type
})
const ids = computed(() => photos.value.map((item) => item.id))
</script>

<template>
  <LoadFailure v-if="failure" :message="failure" :retrying="loading" @retry="loadPlace" />
  <LoadingState v-else-if="!place" label="Loading the place…" />
  <div v-else class="map-sheet">
    <p class="map-sheet__where">
      {{ where }}
      · {{ count(place.events_here.length, 'event', 'events') }} ·
      {{ count(people.length, 'person', 'people') }}
    </p>
    <section v-if="events.length" class="map-sheet__section">
      <Eyebrow>Events here</Eyebrow>
      <ul class="map-sheet__events">
        <li v-for="event in events" :key="event.id">
          <span class="map-sheet__date">{{ event.date?.display ?? 'No date' }}</span>
          <router-link class="fam-quiet-link" :to="eventPath(event.id)">{{
            event.label
          }}</router-link>
          <span v-if="event.people.length" class="map-sheet__who">
            · {{ event.people.map((who) => who.display_name).join(' & ') }}</span
          >
        </li>
      </ul>
      <p v-if="place.events_here.length > events.length" class="map-sheet__more">
        and {{ place.events_here.length - events.length }} more
      </p>
    </section>
    <section v-if="people.length" class="map-sheet__section">
      <Eyebrow>People</Eyebrow>
      <div class="map-sheet__people">
        <router-link
          v-for="person in people.slice(0, PEOPLE)"
          :key="person.id"
          :to="`/people/${person.id}`"
          class="map-sheet__person"
        >
          <Portrait :id="person.id" :url="person.portrait_url" :size="26" />
          <span>{{ person.display_name }}</span>
        </router-link>
        <span v-if="people.length > PEOPLE" class="map-sheet__more"
          >+{{ people.length - PEOPLE }}</span
        >
      </div>
    </section>
    <section v-if="photosFailure" class="map-sheet__section">
      <Eyebrow>Photos</Eyebrow>
      <LoadFailure :message="photosFailure" :retrying="photosLoading" @retry="loadPhotos" />
    </section>
    <section v-else-if="photos.length" class="map-sheet__section">
      <Eyebrow>Photos</Eyebrow>
      <div class="map-sheet__photos">
        <MediaTile
          v-for="(photo, index) in photos.slice(0, PHOTOS)"
          :key="photo.id"
          :item="photo"
          @open="open = index"
        />
      </div>
    </section>
    <MediaViewer v-model:index="open" :ids="ids" :media="photos" />
  </div>
</template>

<style scoped>
.map-sheet {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.map-sheet__section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.map-sheet__where {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 13px;
}
.map-sheet__events {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 13.5px;
}
.map-sheet__date {
  display: inline-block;
  min-width: 86px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
.map-sheet__who {
  color: var(--color-text);
}
.map-sheet__more {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 12.5px;
}
.map-sheet__people {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.map-sheet__photos {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
}
.map-sheet__person {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 3px 10px 3px 3px;
  border-radius: 999px;
  background: var(--color-surface-2);
  color: var(--color-text-strong);
  font-size: 13px;
  text-decoration: none;
}
</style>
