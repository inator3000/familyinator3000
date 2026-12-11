import { ref } from 'vue'

// Which family the screenshots show: one choice for the whole site, kept in localStorage.
// The inline script in config.mts puts a stored choice on <html data-examples> before the
// page paints, and custom.css shows each screenshot's image for it from there; this module
// only follows and changes it. Without JavaScript the default set shows.
export type Family = 'roosevelt' | 'kosach'

export const FAMILIES: { id: Family; name: string; language: string }[] = [
  { id: 'roosevelt', name: 'Roosevelt family', language: 'English' },
  { id: 'kosach', name: 'Kosach family', language: 'Ukrainian' },
]
export const DEFAULT_FAMILY: Family = 'roosevelt'
export const STORAGE_KEY = 'familyinator-docs-examples'

export const family = ref<Family>(DEFAULT_FAMILY)

function shown(): Family {
  return document.documentElement.dataset.examples === 'kosach' ? 'kosach' : DEFAULT_FAMILY
}

export function follow(): void {
  family.value = shown()
}

export function choose(next: Family): void {
  family.value = next
  if (next === DEFAULT_FAMILY) delete document.documentElement.dataset.examples
  else document.documentElement.dataset.examples = next
  try {
    localStorage.setItem(STORAGE_KEY, next)
  } catch {
    // Storage off: the choice holds until the page is reloaded.
  }
}

// The inline script in <head>: runs before the first paint, so no screenshot swaps in view.
export const HEAD_SCRIPT = `try{if(localStorage.getItem(${JSON.stringify(STORAGE_KEY)})==='kosach')document.documentElement.dataset.examples='kosach'}catch(e){}`
