import { describe, expect, it } from 'vitest'
import type { PersonSummary, Sibling, StepParent, Upcoming } from '../../src/api/contracts'
import {
  callNameFits,
  givenName,
  goesByChoices,
  headingName,
  shortName,
  siblingLabel,
  stepParentLabel,
} from '../../src/lib/people'
import { shownCardFields } from '../../src/lib/treeCards'
import { upcomingText } from '../../src/lib/upcoming'

// Western names (Misaka 12-05, topic 2080): short forms use the Goes by name; the full name
// keeps every given name.
const person = (given: string, surname: string, call_name: string | null = null, sex = 'male') =>
  ({
    id: given,
    display_name: `${given} ${surname}`,
    given,
    call_name,
    surname,
    birth_surname: surname,
    sex,
    living: true,
  }) as unknown as PersonSummary

const woodrow = person('Thomas Woodrow', 'Wilson', 'Woodrow')
const edith = person('Edith Bolling', 'Wilson', null, 'female')

describe('Goes by in short forms', () => {
  it('names a person by the Goes by name, else by every given name', () => {
    expect(givenName(woodrow)).toBe('Woodrow')
    expect(shortName(woodrow)).toBe('Woodrow Wilson')
    expect(givenName(edith)).toBe('Edith Bolling')
    expect(shortName(edith)).toBe('Edith Bolling Wilson')
  })

  it('uses it in relation labels and a half-sibling’s «via»', () => {
    const step = { person: edith, parent: woodrow, kind: 'married', ended: false }
    expect(stepParentLabel(step as unknown as StepParent)).toBe("Stepmother · Woodrow's wife")
    const half = { person: edith, kind: 'half', through: [woodrow] }
    expect(siblingLabel(half as unknown as Sibling)).toBe('Half-sister · via Woodrow')
  })

  it('uses it for a couple in Upcoming', () => {
    const item = {
      kind: 'anniversary',
      people: [woodrow, edith],
      years: 41,
      ended: false,
      approx: null,
    } as unknown as Upcoming
    expect(upcomingText(item)).toBe('Woodrow and Edith Bolling Wilson: 41 years married')
  })
})

describe('Goes by choices', () => {
  it('is a word or a run of words of the given names, as written', () => {
    expect(callNameFits('Thomas Woodrow', 'Woodrow')).toBe(true)
    expect(callNameFits('Mary  Ann Louise', 'Mary Ann')).toBe(true)
    expect(callNameFits('Thomas Woodrow', 'woodrow')).toBe(false)
    expect(callNameFits('Thomas Woodrow', 'Woodrow Thomas')).toBe(false)
    expect(callNameFits('Thomas Woodrow', 'Wood')).toBe(false)
  })

  it('offers a chip per word from two words on, and a run already chosen', () => {
    expect(goesByChoices('Hanna', '')).toEqual([])
    expect(goesByChoices('Thomas Woodrow', '')).toEqual(['Thomas', 'Woodrow'])
    expect(goesByChoices('Mary Ann Louise', 'Mary Ann')).toEqual([
      'Mary',
      'Ann',
      'Louise',
      'Mary Ann',
    ])
  })
})

describe('the person page heading', () => {
  const name = {
    given: 'John Fitzgerald',
    patronymic: null,
    surname: 'Kennedy',
    suffix: 'Jr.',
    nickname: 'Jack',
  }
  it('puts the nickname in quotes after the given names', () => {
    expect(headingName(name, 'John Fitzgerald Kennedy Jr.')).toBe(
      'John Fitzgerald “Jack” Kennedy Jr.',
    )
  })
  it('is the display name without a nickname', () => {
    expect(headingName({ ...name, nickname: null }, 'John Fitzgerald Kennedy Jr.')).toBe(
      'John Fitzgerald Kennedy Jr.',
    )
  })
})

describe('the tree cards with Patronymics off', () => {
  it('drop the patronymic line and keep the member’s other lines', () => {
    const chosen = ['patronymic', 'age'] as const
    expect(shownCardFields(chosen, true)).toEqual(['patronymic', 'age'])
    expect(shownCardFields(chosen, false)).toEqual(['age'])
  })
})
