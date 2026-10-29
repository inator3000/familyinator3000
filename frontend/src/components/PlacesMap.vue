<script setup lang="ts">
// The places map: raster tiles from the server's setting (OpenStreetMap's by default), a pin per
// place with coordinates, clusters, and the photos layer. Leaflet only ever loads with the Map
// page (its own chunk, see vite.config.ts).
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import 'leaflet.markercluster'
import 'leaflet/dist/leaflet.css'
import 'leaflet.markercluster/dist/MarkerCluster.css'
import type { MapPhoto, MapPlace, MapTiles } from '../api/contracts'
import { images } from '../lib/media'
import { escapeHtml, mapAttribution, openingView } from '../lib/map'

const props = withDefaults(
  defineProps<{
    places: readonly MapPlace[]
    photos: readonly MapPhoto[]
    tiles: MapTiles
    showPhotos?: boolean
    selected?: string | null
  }>(),
  { showPhotos: false, selected: null },
)
const emit = defineEmits<{
  select: [place: MapPlace]
  photo: [photo: MapPhoto]
  /** After each round of tiles: whether any failed to load (offline, blocked). */
  tiles: [failed: boolean]
}>()

const host = ref<HTMLElement | null>(null)
let map: L.Map | null = null
let pins: L.MarkerClusterGroup | null = null
let photoLayer: L.MarkerClusterGroup | null = null
const markers = new Map<string, L.Marker>()

function pinIcon(place: MapPlace, active: boolean): L.DivIcon {
  return L.divIcon({
    className: 'fam-map-host',
    html:
      `<span class="fam-map-pin${active ? ' is-active' : ''}">` +
      `<span class="fam-map-pin__dot">${place.people}</span>` +
      `<span class="fam-map-pin__name">${escapeHtml(place.name)}</span></span>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  })
}

function clusterIcon(cluster: L.MarkerCluster): L.DivIcon {
  // «N places»: a people total would count a person once per place.
  return L.divIcon({
    className: 'fam-map-host',
    html: `<span class="fam-map-cluster"><b>${cluster.getChildCount()}</b><small>places</small></span>`,
    iconSize: [44, 44],
    iconAnchor: [22, 22],
  })
}

/** A thumbnail's <img> gets its source once its marker is on the map (``fillPhotos``). */
function photoImg(photo: MapPhoto | undefined): string {
  return photo ? `<img alt="" data-photo="${escapeHtml(photo.thumbnail_url)}">` : ''
}

function photoIcon(photo: MapPhoto): L.DivIcon {
  return L.divIcon({
    className: 'fam-map-host',
    html: `<span class="fam-map-photo${photo.source === 'gps' ? ' is-gps' : ''}">${photoImg(photo)}</span>`,
    iconSize: [40, 40],
    // A photo stands above its point on a short stem, so it never hides a place's pin.
    iconAnchor: [20, 50],
  })
}

function photoClusterIcon(cluster: L.MarkerCluster): L.DivIcon {
  const first = cluster.getAllChildMarkers()[0]?.options as { photo?: MapPhoto } | undefined
  return L.divIcon({
    className: 'fam-map-host',
    html: `<span class="fam-map-photo is-stack">${photoImg(first?.photo)}<b>${cluster.getChildCount()}</b></span>`,
    iconSize: [44, 44],
    iconAnchor: [22, 54],
  })
}

/** Load the thumbnails of what was just drawn (the API's images need the session). */
function fillPhotos(element: HTMLElement | undefined) {
  for (const img of element?.querySelectorAll<HTMLImageElement>('img[data-photo]') ?? []) {
    const url = img.dataset.photo!
    img.removeAttribute('data-photo')
    images
      .objectUrl(url)
      .then((src) => {
        img.src = src
      })
      .catch(() => img.classList.add('is-missing'))
  }
}

function drawPhotos() {
  photoLayer?.remove()
  photoLayer = null
  if (!map || !props.showPhotos || !props.photos.length) return
  const layer = L.markerClusterGroup({
    iconCreateFunction: photoClusterIcon,
    showCoverageOnHover: false,
    maxClusterRadius: 50,
  })
  for (const photo of props.photos) {
    const marker = L.marker([photo.latitude, photo.longitude], {
      icon: photoIcon(photo),
      title: photo.title,
      photo,
    } as L.MarkerOptions)
    marker.on('click', () => emit('photo', photo))
    layer.addLayer(marker)
  }
  photoLayer = layer.addTo(map)
}

function drawPins() {
  pins?.remove()
  markers.clear()
  if (!map) return
  pins = L.markerClusterGroup({
    iconCreateFunction: clusterIcon,
    showCoverageOnHover: false,
    maxClusterRadius: 60,
    clusterPane: 'famPlaces',
  })
  for (const place of props.places) {
    const marker = L.marker([place.latitude, place.longitude], {
      icon: pinIcon(place, place.id === props.selected),
      title: place.name,
      pane: 'famPlaces',
    })
    marker.on('click', () => emit('select', place))
    markers.set(place.id, marker)
    pins.addLayer(marker)
  }
  pins.addTo(map)
}

onMounted(() => {
  if (!host.value) return
  map = L.map(host.value, { zoomControl: false, worldCopyJump: true, minZoom: 2 })
  L.control.zoom({ position: 'bottomright' }).addTo(map)
  map.attributionControl.setPrefix(false)
  let failed = 0
  L.tileLayer(props.tiles.url, {
    maxZoom: 18,
    attribution: mapAttribution(props.tiles.attribution),
  })
    .on('loading', () => {
      failed = 0
    })
    .on('tileerror', () => {
      failed += 1
    })
    .on('load', () => emit('tiles', failed > 0))
    .addTo(map)
  // The places' pins and clusters stay above the photos.
  map.createPane('famPlaces').style.zIndex = '650'
  map.on('layeradd', (event) => fillPhotos((event.layer as L.Marker).getElement?.()))
  drawPins()
  drawPhotos()
  home()
})

watch(() => [props.showPhotos, props.photos] as const, drawPhotos)
watch(() => props.places, drawPins)
watch(
  () => props.selected,
  (now, before) => {
    for (const id of [now, before]) {
      const place = props.places.find((item) => item.id === id)
      if (place) markers.get(place.id)?.setIcon(pinIcon(place, place.id === now))
    }
  },
)

/** What the map shows: the places, and the photos while their layer is on. */
function points(): readonly { latitude: number; longitude: number }[] {
  return props.showPhotos ? [...props.places, ...props.photos] : props.places
}

/** The opening view: where most of what the map shows is (see ``openingView``). */
function home() {
  if (!map) return
  const view = openingView(points())
  if (view) map.fitBounds(L.latLngBounds(view).pad(0.12), { maxZoom: 9 })
  else map.setView([49, 31], 5)
}

/** Fit: every place, and every photo while they are shown. */
function fit() {
  const all = points()
  if (!map || !all.length) return
  const bounds = L.latLngBounds(all.map((p): [number, number] => [p.latitude, p.longitude]))
  map.fitBounds(bounds.pad(0.08), { maxZoom: 12 })
}

/** Move a place out from under its sheet: left of it on a computer, above it on a phone. */
function reveal(place: MapPlace) {
  if (!map) return
  const size = map.getSize()
  const at = map.latLngToContainerPoint([place.latitude, place.longitude])
  if (size.x > 640) {
    // Left of the centred 380 px sheet, with room for the pin's name label.
    const target = Math.max(40, (size.x - 380) / 2 - 150)
    if (at.x > target) map.panBy([at.x - target, 0])
  } else {
    const target = size.y * 0.22
    if (at.y > size.y * 0.35) map.panBy([at.x - size.x / 2, at.y - target])
  }
}
defineExpose({ fit, reveal })

onBeforeUnmount(() => {
  map?.remove()
  map = null
})
</script>

<template>
  <div ref="host" class="fam-map" role="region" aria-label="Map of places" />
</template>

<style>
.fam-map {
  width: 100%;
  height: 100%;
  background: #1d1f24;
  font: inherit;
}
/* Standard map tiles are light; turned like the kit's dark surfaces. */
.fam-map .leaflet-tile-pane {
  filter: invert(1) hue-rotate(180deg) brightness(0.92) contrast(0.88) saturate(0.6);
}
.fam-map .leaflet-control-attribution {
  padding: 2px 8px;
  border-top-left-radius: 6px;
  background: rgb(30 31 36 / 0.86);
  color: var(--color-text-muted);
  font-size: 11px;
}
.fam-map .leaflet-control-attribution a {
  color: var(--color-text);
}
.fam-map .leaflet-bar {
  border: 1px solid var(--color-border);
}
.fam-map .leaflet-bar a {
  width: 34px;
  height: 34px;
  line-height: 34px;
  background: var(--color-surface-2);
  color: var(--color-text-strong);
  border-color: var(--color-border);
}
.fam-map-host {
  background: none;
  border: 0;
}
.fam-map-pin {
  position: relative;
  display: inline-flex;
  align-items: center;
}
.fam-map-pin__dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--color-brand);
  color: #0f1220;
  font-size: 12px;
  font-weight: 700;
  box-shadow:
    0 0 0 3px rgb(139 158 247 / 0.28),
    0 2px 6px rgb(0 0 0 / 0.5);
}
.fam-map-pin__name {
  position: absolute;
  left: 32px;
  padding: 2px 7px;
  border: 1px solid rgb(139 158 247 / 0.22);
  border-radius: 6px;
  background: rgb(30 31 36 / 0.86);
  color: var(--color-text-strong);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.fam-map-pin.is-active .fam-map-pin__dot {
  background: #fff;
  box-shadow:
    0 0 0 4px var(--color-brand),
    0 2px 8px rgb(0 0 0 / 0.6);
}
.fam-map-cluster {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: rgb(139 158 247 / 0.9);
  color: #0f1220;
  line-height: 1;
  box-shadow:
    0 0 0 6px rgb(139 158 247 / 0.25),
    0 2px 8px rgb(0 0 0 / 0.5);
}
.fam-map-cluster b {
  font-size: 15px;
}
.fam-map-cluster small {
  font-size: 9px;
  font-weight: 600;
}
.fam-map-photo {
  position: relative;
  display: inline-block;
  width: 40px;
  height: 40px;
  border: 2px solid #f2f2f5;
  border-radius: 10px;
  background: var(--color-surface-2);
  box-shadow: 0 2px 8px rgb(0 0 0 / 0.55);
}
.fam-map-photo img {
  width: 100%;
  height: 100%;
  border-radius: 8px;
  object-fit: cover;
}
.fam-map-photo img:not([src]),
.fam-map-photo img.is-missing {
  visibility: hidden;
}
.fam-map-photo::before {
  content: '';
  position: absolute;
  left: 50%;
  bottom: -10px;
  width: 2px;
  height: 8px;
  margin-left: -1px;
  background: #f2f2f5;
}
/* Green: the position is the photo's own GPS; none: it stands at its place. */
.fam-map-photo.is-gps::after {
  content: '';
  position: absolute;
  right: -5px;
  bottom: -5px;
  width: 12px;
  height: 12px;
  border: 2px solid #1d1f24;
  border-radius: 50%;
  background: #6fd3a8;
}
.fam-map-photo.is-stack {
  width: 44px;
  height: 44px;
  box-shadow:
    4px 4px 0 -1px #c9cad3,
    0 2px 8px rgb(0 0 0 / 0.55);
}
.fam-map-photo.is-stack b {
  position: absolute;
  top: -8px;
  right: -8px;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: 10px;
  background: var(--color-brand);
  color: #0f1220;
  font-size: 11px;
  line-height: 20px;
  text-align: center;
}
</style>
