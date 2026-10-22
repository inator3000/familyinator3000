import { describe, expect, it } from 'vitest'
import type { TreePathLink } from '../../src/api/contracts'
import { type PathPerson, type PathStep, pathSentence, pathSteps } from '../../src/lib/treePath'

// The path's steps and sentence with Ukrainian relation names: every step word in Ukrainian,
// the possessive agreeing with the noun, a couple as "дід і баба".

const PEOPLE: Record<string, Omit<PathPerson, 'id' | 'full'>> = {
  ivan: { name: 'Ivan', sex: 'male' },
  mykola: { name: 'Mykola', sex: 'male' },
  stepan: { name: 'Stepan', sex: 'male' },
  hryhorii: { name: 'Hryhorii', sex: 'male' },
  ostap: { name: 'Ostap', sex: 'male' },
  vasyl: { name: 'Vasyl', sex: 'male' },
  roman: { name: 'Roman', sex: 'male' },
  petro: { name: 'Petro', sex: 'male' },
  olena: { name: 'Olena', sex: 'female' },
  oksana: { name: 'Oksana', sex: 'female' },
  taras: { name: 'Taras', sex: 'male' },
  kateryna: { name: 'Kateryna', sex: 'female' },
  andrii: { name: 'Andrii', sex: 'male' },
  bohdan: { name: 'Bohdan', sex: 'male' },
  sasha: { name: 'Sasha', sex: 'unknown' },
}
const person = (id: string): PathPerson => ({ id, full: `${PEOPLE[id]!.name} K.`, ...PEOPLE[id]! })
function chain(ids: string[], kinds: TreePathLink['kind'][], family = (i: number) => `f${i}`) {
  return {
    people: ids,
    links: kinds.map((kind, i) => ({
      from_id: ids[i]!,
      to_id: ids[i + 1]!,
      kind,
      family_id: family(i),
    })),
  }
}
const read = (steps: PathStep[]) =>
  steps
    .map((step) => {
      const who = [step, ...(step.partners ?? [])].map((p) => p.name).join(' & ')
      return step.role ? `${who} (${step.role})` : who
    })
    .join(' → ')
const uk = (
  path: ReturnType<typeof chain>,
  who: (id: string) => PathPerson = person,
  partners = new Set<string>(),
  couples = new Map<string, string[]>(),
) => read(pathSteps(path, who, partners, couples, 'uk'))

describe('the steps of a path in Ukrainian', () => {
  it('names the climb from the first person, then each step from the one before', () => {
    const second = chain(
      ['ivan', 'mykola', 'stepan', 'hryhorii', 'ostap', 'roman', 'petro'],
      ['parent', 'parent', 'parent', 'child', 'child', 'child'],
    )
    expect(uk(second)).toBe(
      'Ivan → Mykola (батько) → Stepan (дід) → Hryhorii (прадід) → ' +
        'Ostap (його син) → Roman (його син) → Petro (його син)',
    )
  })

  it('adds a "пра" per generation up to three, then names the generation', () => {
    const ids = ['ivan', 'mykola', 'stepan', 'hryhorii', 'vasyl', 'roman', 'petro', 'taras']
    const up = chain(ids, Array(7).fill('parent'))
    expect(pathSteps(up, person, new Set(), new Map(), 'uk').map((s) => s.role)).toEqual([
      '',
      'батько',
      'дід',
      'прадід',
      'прапрадід',
      'прапрапрадід',
      'предок у 6-му поколінні',
      'предок у 7-му поколінні',
    ])
    const down = chain(
      ['ivan', 'mykola', 'stepan', 'olena', 'vasyl', 'roman', 'petro'],
      Array(6).fill('child'),
    )
    expect(pathSteps(down, person, new Set(), new Map(), 'uk').map((s) => s.role)).toEqual([
      '',
      'син',
      'онук',
      'правнучка',
      'праправнук',
      'прапраправнук',
      'нащадок у 6-му поколінні',
    ])
  })

  it('reads an in-law and a step-parent through the marriage, the possessive by the noun', () => {
    const inLaw = chain(['ivan', 'kateryna', 'andrii', 'bohdan'], ['partner', 'parent', 'child'])
    expect(uk(inLaw)).toBe('Ivan → Kateryna (дружина) → Andrii (її батько) → Bohdan (його син)')
    const step = chain(['ivan', 'olena', 'taras'], ['parent', 'partner'], () => 'together')
    expect(uk(step)).toBe('Ivan → Olena (мати) → Taras (її чоловік)')
    expect(uk(step, person, new Set(['together']))).toBe('Ivan → Olena (мати) → Taras (її партнер)')
    // Someone of unknown sex: both words, or the neutral дитина; "їхній" agrees with the noun.
    expect(uk(chain(['sasha', 'petro'], ['child']))).toBe('Sasha → Petro (син)')
    expect(uk(chain(['ivan', 'sasha', 'petro'], ['child', 'child']))).toBe(
      'Ivan → Sasha (дитина) → Petro (онук)',
    )
    expect(uk(chain(['ivan', 'sasha', 'petro'], ['parent', 'child']))).toBe(
      'Ivan → Sasha (батько чи мати) → Petro (їхній син)',
    )
    expect(uk(chain(['ivan', 'sasha', 'oksana'], ['parent', 'child']))).toBe(
      'Ivan → Sasha (батько чи мати) → Oksana (їхня донька)',
    )
    expect(uk(chain(['ivan', 'petro', 'sasha'], ['parent', 'child']))).toBe(
      'Ivan → Petro (батько) → Sasha (його дитина)',
    )
    // Through you, the next step is yours.
    const you = (id: string) =>
      id === 'ivan' ? { ...person(id), name: 'You', you: true } : person(id)
    const through = chain(['kateryna', 'mykola', 'ivan', 'oksana'], ['parent', 'child', 'child'])
    expect(uk(through, you)).toBe(
      'Kateryna → Mykola (батько) → You (його син) → Oksana (твоя донька)',
    )
  })

  it('names a couple the chain turns at as one step and the next as theirs', () => {
    const cousins = chain(
      ['ivan', 'mykola', 'stepan', 'ostap', 'roman'],
      ['parent', 'parent', 'child', 'child'],
    )
    expect(uk(cousins, person, new Set(), new Map([['stepan', ['kateryna']]]))).toBe(
      'Ivan → Mykola (батько) → Stepan & Kateryna (дід і баба) → Ostap (їхній син) → Roman (його син)',
    )
    const siblings = chain(['ivan', 'petro', 'oksana'], ['parent', 'child'])
    expect(uk(siblings, person, new Set(), new Map([['petro', ['olena']]]))).toBe(
      'Ivan → Petro & Olena (батьки) → Oksana (їхня донька)',
    )
    const inLaw = chain(['ivan', 'kateryna', 'andrii', 'bohdan'], ['partner', 'parent', 'child'])
    expect(uk(inLaw, person, new Set(), new Map([['andrii', ['olena']]]))).toBe(
      'Ivan → Kateryna (дружина) → Andrii & Olena (її батьки) → Bohdan (їхній син)',
    )
  })

  it('leaves the English words alone by default', () => {
    const step = chain(['ivan', 'olena', 'taras'], ['parent', 'partner'])
    expect(read(pathSteps(step, person))).toBe('Ivan → Olena (mother) → Taras (her husband)')
  })
})

describe('the path sentence in Ukrainian', () => {
  const found = {
    people: ['a', 'b'],
    kinship: { name: 'троюрідний дядько', coefficient: '1/64', blood: true },
  }

  it('is the name with the distance, after whoever it names', () => {
    expect(pathSentence(found, { to: 'Petro', from: 'Ivan', fromHome: true }, 'uk')).toBe(
      'Petro: троюрідний дядько · 1/64',
    )
    expect(pathSentence(found, { to: 'Petro', from: 'Ivan', fromHome: false }, 'uk')).toBe(
      'Petro: троюрідний дядько · 1/64',
    )
    expect(
      pathSentence(found, { to: 'Andrii', from: 'Ivan', fromHome: false, toHome: true }, 'uk'),
    ).toBe('You: троюрідний дядько · 1/64')
    const inLaw = {
      people: ['a', 'b'],
      kinship: { name: 'шурин', coefficient: null, blood: false },
    }
    expect(pathSentence(inLaw, { to: 'Bohdan', from: 'Ivan', fromHome: true }, 'uk')).toBe(
      'Bohdan: шурин',
    )
    expect(
      pathSentence(
        { people: [], kinship: null },
        { to: 'Ostap', from: 'Ivan', fromHome: true },
        'uk',
      ),
    ).toBe('Not related through recorded links')
  })
})
