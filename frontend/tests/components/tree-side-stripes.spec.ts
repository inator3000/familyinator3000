import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import { danylo } from '../support/danyloTree'

// The family-side stripe on a card: one colour, or each side's colour along the edge for a
// person on several sides (pedigree collapse), in the legend's order.
let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

// The API's person fields the cards read, around the fixture's ids, sexes and generations.
const tree = {
  ...danylo,
  up: 2,
  down: 1,
  mode: 'all',
  total: danylo.people.length,
  people: danylo.people.map((person) => ({
    ...person,
    display_name: person.id,
    patronymic: null,
    surname: null,
    birth_surname: null,
    other_names: [],
    living: false,
    lifespan: '',
    birth: null,
    death: null,
    approx: false,
    conflict: false,
    conflicts: [],
    occupation: null,
    age: null,
    age_at_death: null,
    sourced: false,
    unsourced_events: 0,
    unsourced_names: 0,
    portrait_url: null,
    updated_at: '2026-01-01T00:00:00Z',
  })),
} as unknown as Tree

const stripeOf = (id: string) =>
  wrapper!
    .findAll('.fam-node')
    .find((node) => node.attributes('aria-label')?.startsWith(id))!
    .find<HTMLElement>('.fam-node__stripe').element.style.background

describe('family-side stripes', () => {
  it.each([false, true])(
    'splits the stripe of a person on two sides (newer on top: %s)',
    (newerOnTop) => {
      wrapper = mount(TreeCanvas, {
        props: { tree, newerOnTop, sides: true },
      })
      expect(stripeOf('Ivan')).toBe('var(--fam-side-paternal)')
      const lev = stripeOf('Lev')
      expect(lev).toContain('linear-gradient')
      const paternal = lev.indexOf('var(--fam-side-paternal)')
      const maternal = lev.indexOf('var(--fam-side-maternal)')
      expect(paternal).toBeGreaterThan(-1)
      expect(maternal).toBeGreaterThan(paternal)
    },
  )
})
