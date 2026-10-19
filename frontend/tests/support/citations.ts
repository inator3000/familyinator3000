import { flushPromises } from '@vue/test-utils'
import type { Citation, SourceRef, SourceSummary } from '../../src/api/contracts'

export const S1_ID = '01a1556d-0000-7000-8000-0000000005a1'
export const S4_ID = '01a1556d-0000-7000-8000-0000000005a4'

const DAPO_REF = {
  id: '01a1556d-0000-7000-8000-0000000000d1',
  name: 'State Archive of Poltava Oblast',
  short_name: 'DAPO',
}

export const S1: SourceRef = {
  id: S1_ID,
  number: 1,
  label: 'S1',
  title: 'Metric book, Transfiguration Church, Velyki Sorochyntsi, 1921',
  kind: 'church_record',
  call_number: 'f. 1011, op. 1, spr. 2133',
  repository: DAPO_REF,
}
export const S4: SourceRef = {
  id: S4_ID,
  number: 4,
  label: 'S4',
  title: 'Letter from Hanna to her sister Nina, spring 1947',
  kind: 'letter',
  call_number: null,
  repository: null,
}

export function summaryOf(ref: SourceRef): SourceSummary {
  return {
    ...ref,
    author: null,
    date: null,
    citations: 1,
    people: 1,
    last_cited_at: null,
    updated_at: '2026-10-19T00:00:00Z',
  }
}

/** A citation as the API gives it. */
export function citationOut(
  id: string,
  source: SourceRef,
  fields: Partial<Citation> = {},
): Citation {
  return {
    id,
    source,
    page: null,
    quality: null,
    excerpt: null,
    note: null,
    target: {
      kind: 'event',
      event_id: null,
      person_name_id: null,
      family_id: null,
      child_id: null,
      person_id: null,
    },
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
    ...fields,
  }
}

export const sourcePage = (items: SourceSummary[]) =>
  Response.json({ items, next_cursor: null, has_more: false, total: items.length })

export function buttonNamed(label: string, root: ParentNode = document.body): HTMLButtonElement {
  const found = [...root.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

/** An input or textarea by its aria-label (`:input-props`) or placeholder. */
export function control(label: string, root: ParentNode = document.body): HTMLInputElement {
  const found = root.querySelector<HTMLInputElement>(
    `input[aria-label="${label}"], textarea[aria-label="${label}"], input[placeholder="${label}"]`,
  )
  if (!found) throw new Error(`no ${label} field`)
  return found
}

export async function typeInto(label: string, value: string, root: ParentNode = document.body) {
  const input = control(label, root)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

/** Waits out a search box's debounce. */
export async function settle(ms = 250) {
  await new Promise((resolve) => setTimeout(resolve, ms))
  await flushPromises()
}
