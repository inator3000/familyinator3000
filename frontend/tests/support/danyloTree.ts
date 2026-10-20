import type { TreeInput } from '../../src/lib/treeLayout'

// A fictional family (every name and date invented) seen from Danylo:
// - his parents Bohdan and Orysia (divorced), his sister Sofiia, married to Hlib, whose parents
//   are Ostap and Vira; Sofiia's daughter Ira;
// - his father's parents Ivan and Hanna, his aunt Lesia with her husband Marko and their son
//   Taras; his father's second wife Zlata, their son Yurii (Danylo's half-brother) and Zlata's
//   son Kyrylo (Bohdan's step-son);
// - his mother's parents Petro and Nina, his uncle Andrii with his wife Olha, their daughter
//   Kira and the girl they adopted, Dana;
// - the cousins Taras and Kira (one from each side) and their son Lev;
// - his first wife Alla (divorced), his wife Mariia and their son Roma; her parents Stepan and
//   Yevheniia, her sister Kateryna, Stepan's parents Hryhorii and Paraska and brother Vasyl.
export type Relation = 'birth' | 'adopted' | 'step' | 'foster' | 'unknown'
export const person = (id: string, generation: number, sex: 'male' | 'female') => {
  return { id, generation, sex, given: id }
}
export const child = (
  person_id: string,
  position = 0,
  relation1: Relation = 'birth',
  relation2 = relation1,
) => ({
  person_id,
  position,
  relation1,
  relation2,
})
export const family = (
  id: string,
  partner1_id: string | null,
  partner2_id: string | null,
  children: ReturnType<typeof child>[],
  more: Partial<TreeInput['families'][number]> = {},
): TreeInput['families'][number] => ({
  id,
  partner1_id,
  partner2_id,
  children,
  kind: 'married',
  marriage: null,
  divorce: null,
  ended: false,
  ...more,
})

export const danylo: TreeInput = {
  focus_id: 'Danylo',
  people: [
    person('Ivan', -2, 'male'),
    person('Hanna', -2, 'female'),
    person('Petro', -2, 'male'),
    person('Nina', -2, 'female'),
    person('Hryhorii', -2, 'male'),
    person('Paraska', -2, 'female'),
    person('Bohdan', -1, 'male'),
    person('Orysia', -1, 'female'),
    person('Zlata', -1, 'female'),
    person('Lesia', -1, 'female'),
    person('Marko', -1, 'male'),
    person('Andrii', -1, 'male'),
    person('Olha', -1, 'female'),
    person('Ostap', -1, 'male'),
    person('Vira', -1, 'female'),
    person('Stepan', -1, 'male'),
    person('Yevheniia', -1, 'female'),
    person('Vasyl', -1, 'male'),
    person('Danylo', 0, 'male'),
    person('Sofiia', 0, 'female'),
    person('Hlib', 0, 'male'),
    person('Yurii', 0, 'male'),
    person('Kyrylo', 0, 'male'),
    person('Taras', 0, 'male'),
    person('Kira', 0, 'female'),
    person('Dana', 0, 'female'),
    person('Alla', 0, 'female'),
    person('Mariia', 0, 'female'),
    person('Kateryna', 0, 'female'),
    person('Ira', 1, 'female'),
    person('Lev', 1, 'male'),
    person('Roma', 1, 'male'),
  ],
  families: [
    family('ivans', 'Ivan', 'Hanna', [child('Bohdan', 0), child('Lesia', 1)]),
    family('petros', 'Petro', 'Nina', [child('Orysia', 0), child('Andrii', 1)]),
    family('hryhoriis', 'Hryhorii', 'Paraska', [child('Stepan', 0), child('Vasyl', 1)]),
    family('parents', 'Bohdan', 'Orysia', [child('Danylo', 0), child('Sofiia', 1)], {
      marriage: '1980',
      divorce: '1992',
      ended: true,
    }),
    family('second', 'Bohdan', 'Zlata', [child('Kyrylo', 0, 'step', 'birth'), child('Yurii', 1)], {
      marriage: '1994',
    }),
    family('lesias', 'Marko', 'Lesia', [child('Taras', 0)], { kind: 'partners' }),
    family('andriis', 'Andrii', 'Olha', [child('Kira', 0), child('Dana', 1, 'adopted')], {
      kind: 'unknown',
      marriage: '1985',
    }),
    family('hlibs', 'Ostap', 'Vira', [child('Hlib', 0)], { kind: 'unknown' }),
    family('sofiias', 'Hlib', 'Sofiia', [child('Ira', 0)]),
    family('cousins', 'Taras', 'Kira', [child('Lev', 0)]),
    family('first', 'Danylo', 'Alla', [], { marriage: '2005', divorce: '2010', ended: true }),
    family('own', 'Danylo', 'Mariia', [child('Roma', 0)], { marriage: '2012' }),
    family('stepans', 'Stepan', 'Yevheniia', [child('Mariia', 0), child('Kateryna', 1)]),
  ],
  missing_parents: [],
  more_up: [],
  more_down: [],
}
