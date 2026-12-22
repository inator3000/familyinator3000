import type { EventPage, EventType, ParticipantRole, PersonEvent } from '../api/contracts'

type Option<T> = { label: string; value: T }

/** Types whose principals are people. */
export const PERSON_TYPES: Option<EventType>[] = [
  { label: 'Birth', value: 'birth' },
  { label: 'Baptism', value: 'baptism' },
  { label: 'Death', value: 'death' },
  { label: 'Burial', value: 'burial' },
  { label: 'Cremation', value: 'cremation' },
  { label: 'Residence', value: 'residence' },
  { label: 'Move', value: 'move' },
  { label: 'Occupation', value: 'occupation' },
  { label: 'Education', value: 'education' },
  { label: 'Military service', value: 'military_service' },
  { label: 'Emigration', value: 'emigration' },
  { label: 'Immigration', value: 'immigration' },
  { label: 'Census', value: 'census' },
]

/** Types whose one principal is a family. */
export const FAMILY_TYPES: Option<EventType>[] = [
  { label: 'Marriage', value: 'marriage' },
  { label: 'Divorce', value: 'divorce' },
  { label: 'Engagement', value: 'engagement' },
  { label: 'Annulment', value: 'annulment' },
  { label: 'Separation', value: 'separation' },
]

/** The type picker's value: an event type, or which kind of custom event. */
export type TypeChoice = EventType | 'family_custom'

export function isFamilyChoice(choice: TypeChoice | null): boolean {
  return choice === 'family_custom' || FAMILY_TYPES.some((type) => type.value === choice)
}

export const OTHER_ROLES: Option<ParticipantRole>[] = [
  { label: 'Witness', value: 'witness' },
  { label: 'Godparent', value: 'godparent' },
  { label: 'Officiant', value: 'officiant' },
  { label: 'Informant', value: 'informant' },
  { label: 'Other', value: 'other' },
]

export function roleLabel(role: ParticipantRole): string {
  return OTHER_ROLES.find((option) => option.value === role)?.label ?? 'Principal'
}

/** Family event types where a second record competes with the first (the partner row shows one). */
const ONCE_PER_FAMILY = new Set<string>(['marriage', 'divorce'])

/**
 * Claims that compete: the person's own principal events of a conflicting type, and
 * two marriage (or divorce) records of one family. Keyed by the preferred one's id.
 */
export function competingClaims(
  events: PersonEvent[],
  conflicts: string[],
): Map<string, PersonEvent[]> {
  const groups = new Map<string, PersonEvent[]>()
  for (const event of events) {
    if (event.role !== 'principal') continue
    let group: string | null = null
    if (!event.family && conflicts.includes(event.type)) group = `p:${event.type}`
    else if (event.family && ONCE_PER_FAMILY.has(event.type))
      group = `f:${event.family.id}:${event.type}`
    if (!group) continue
    groups.set(group, [...(groups.get(group) ?? []), event])
  }
  const found = new Map<string, PersonEvent[]>()
  for (const claims of groups.values()) {
    if (claims.length < 2) continue
    const preferred = claims.find((claim) => claim.preferred) ?? claims[0]!
    found.set(
      preferred.id,
      claims.filter((claim) => claim !== preferred),
    )
  }
  return found
}

/** An event's own page. */
export function eventPath(id: string): string {
  return `/events/${id}`
}

/** What the browser calls an event's page: «Marriage, 14 Feb 1931: Taras Melnyk & Olena Bondar». */
export function eventTitle(event: EventPage): string {
  const partners = new Map(event.families.map((family) => [family.id, family.partners]))
  const names = event.participants
    .filter((one) => one.role === 'principal')
    .flatMap((one) => {
      const found = one.family_id ? partners.get(one.family_id) : undefined
      return found?.length ? found.map((partner) => partner.display_name) : [one.display_name]
    })
  const what = [event.label, event.date?.display].filter(Boolean).join(', ')
  return names.length ? `${what}: ${names.join(' & ')}` : what
}
