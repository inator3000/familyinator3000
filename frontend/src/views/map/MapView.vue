<script setup lang="ts">
// The Map page: the places with coordinates on
// map tiles, the whole surface like the tree with kit glass chrome. A pin opens the place's sheet;
// the photos layer is off until switched on (kept on the device), except in an archive whose only
// coordinates are its photos': there it starts on, unless the user turned it off.
import { computed, ref, shallowRef } from 'vue'
import {
  Button,
  Card,
  CardContent,
  EmptyState,
  FloatingPanel,
  Icon,
  InlineNotice,
  Loading,
  Toggle,
  useStoredChoice,
  requestFailureMessage,
  LoadFailure,
  icons,
} from '@inator3000/ui-kit/v2'
import { api } from '../../api/client'
import type { MapData, MapPhoto, MapPlace } from '../../api/contracts'
import MapPlaceSheet from '../../components/MapPlaceSheet.vue'
import MediaViewer from '../../components/MediaViewer.vue'
import PlacesMap from '../../components/PlacesMap.vue'
import { mapSummary, withoutCoordinatesNote } from '../../lib/map'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const data = shallowRef<MapData | null>(null)
const failure = ref('')
const loading = ref(false)
const tilesFailed = ref(false)
const photosChoice = useStoredChoice(
  'familyinator.map.photos',
  ['auto', 'off', 'on'] as const,
  'auto',
)
/** Only photos have coordinates: the photos are what the map has to show. */
const photosOnly = computed(
  () => !!data.value && !data.value.places.length && !!data.value.photos.length,
)
const showPhotos = computed({
  get: () => (photosChoice.value === 'auto' ? photosOnly.value : photosChoice.value === 'on'),
  set: (on: boolean) => {
    photosChoice.value = on ? 'on' : 'off'
  },
})
const selected = shallowRef<MapPlace | null>(null)
const page = ref<HTMLElement | null>(null)
const map = ref<InstanceType<typeof PlacesMap> | null>(null)
/** A photo with no pin to open opens in the viewer. */
const viewing = shallowRef<string[]>([])
const viewerIndex = ref<number | null>(null)

async function load() {
  loading.value = true
  failure.value = ''
  try {
    data.value = await api.mapPlaces()
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The map could not be loaded')
  } finally {
    loading.value = false
  }
}
void load()

const empty = computed(() => !!data.value && !data.value.places.length && !data.value.photos.length)
const summary = computed(() =>
  data.value
    ? mapSummary(data.value.places.length, data.value.photos.length, showPhotos.value)
    : '',
)
const fitLabel = computed(() => (showPhotos.value ? 'Fit all places and photos' : 'Fit all places'))
const sheetOpen = computed({
  get: () => !!selected.value,
  set: (open: boolean) => {
    if (!open) selected.value = null
  },
})

function select(place: MapPlace) {
  selected.value = place
  map.value?.reveal(place)
}
function openPhoto(photo: MapPhoto) {
  const place = photo.place_id ? data.value?.places.find((p) => p.id === photo.place_id) : null
  if (place) return select(place)
  viewing.value = [photo.id]
  viewerIndex.value = 0
}
</script>

<template>
  <main ref="page" class="map-page">
    <!-- The page's heading for screen readers; the map shows what it is. -->
    <h1 class="sr-only">Map</h1>
    <div v-if="!data" class="map-page__state">
      <LoadFailure v-if="failure" :message="failure" :retrying="loading" @retry="load" />
      <Loading v-else label="Loading the map…" />
    </div>
    <div v-else-if="empty" class="map-page__state">
      <Card
        ><CardContent padding="even">
          <EmptyState
            title="No places on the map yet"
            :description="
              auth.canWrite
                ? 'A place shows here once it has coordinates: set its latitude and longitude in Edit place, or import a GEDCOM file whose places have them.'
                : 'A place shows here once it has coordinates.'
            "
          >
            <template #actions>
              <Button variant="primary" to="/places">Open Places</Button>
            </template>
          </EmptyState>
        </CardContent></Card
      >
    </div>
    <template v-else>
      <PlacesMap
        ref="map"
        :places="data.places"
        :photos="data.photos"
        :tiles="data.tiles"
        :show-photos="showPhotos"
        :selected="selected?.id ?? null"
        @select="select"
        @photo="openPhoto"
        @tiles="tilesFailed = $event"
      />
      <div class="map-page__top">
        <div class="map-page__bar inator-glass">
          <span class="map-page__count">{{ summary }}</span>
          <label class="map-page__switch">
            <Icon :size="16"><icons.photos /></Icon>
            <span>Photos</span>
            <Toggle v-model="showPhotos" aria-label="Show photos on the map" />
          </label>
          <Button icon-only :aria-label="fitLabel" @click="map?.fit()"
            ><template #icon><icons.maximize /></template></Button
          >
        </div>
        <router-link
          v-if="data.without_coordinates"
          class="map-page__note inator-glass"
          to="/places?coordinates=without"
        >
          {{ withoutCoordinatesNote(data.without_coordinates) }}
        </router-link>
        <InlineNotice v-if="tilesFailed" tone="warning" class="map-page__tiles">
          Map tiles did not load — offline or blocked; places still work.
        </InlineNotice>
      </div>
      <FloatingPanel
        v-model:show="sheetOpen"
        :title="selected?.name ?? ''"
        :surface="page"
        :width="380"
        phone="sheet"
        light-dismiss
        close-label="Close the place"
      >
        <MapPlaceSheet v-if="selected" :place-id="selected.id" />
        <template #footer>
          <Button variant="primary" v-if="selected" :to="`/places/${selected.id}`"
            >Open place</Button
          >
        </template>
      </FloatingPanel>
      <MediaViewer v-model:index="viewerIndex" :ids="viewing" />
    </template>
  </main>
</template>

<style scoped>
.map-page {
  /* The floating chrome is kit glass, see-through at 55 % over the map, as on the tree. */
  --inator-glass-mix: 55%;
  --inator-glass-filter: blur(20px) saturate(160%);
  position: relative;
  height: 100%;
  min-height: 480px;
  overflow: hidden;
  background: var(--color-surface-0);
}
/* The map runs on under the phone's floating tab bar; its bottom corners (zoom, attribution)
   stand over it: `--ik-app-tabs-height` is how far the kit's bar reaches up from the foot (the
   safe area while the bar is away, nothing on a desktop). */
.map-page :deep(.leaflet-bottom) {
  bottom: var(--ik-app-tabs-height, env(safe-area-inset-bottom, 0px));
}
.map-page__state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 16px;
}
.map-page__top {
  position: absolute;
  z-index: 1000;
  top: 12px;
  left: 12px;
  right: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px;
  pointer-events: none;
}
.map-page__top > * {
  pointer-events: auto;
}
.map-page__bar {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 40px;
  padding: 4px 6px 4px 12px;
  border-radius: var(--inator-page-card-radius);
}
.map-page__count {
  color: var(--color-text);
  font-size: 13px;
  white-space: nowrap;
}
.map-page__switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--color-text-strong);
  font-size: 13px;
  cursor: pointer;
}
.map-page__note {
  display: inline-flex;
  align-items: center;
  min-height: 40px;
  padding: 0 12px;
  border-radius: var(--inator-page-card-radius);
  color: var(--color-text);
  font-size: 12.5px;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}
.map-page__note:hover {
  color: var(--color-text-strong);
}
.map-page__tiles {
  flex-basis: 100%;
  max-width: 520px;
}
@media (max-width: 640px) {
  .map-page__top {
    top: 8px;
    left: 8px;
    right: 8px;
  }
  .map-page__bar {
    flex: 1 1 100%;
    justify-content: space-between;
  }
}
</style>
