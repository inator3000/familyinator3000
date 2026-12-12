import { isApiError } from '@inator3000/ui-kit/api'

/**
 * Field messages from a 422: FastAPI's validation list (`loc`) or the app's
 * `{code, message, params.path}`. Keys are the dotted path below the body,
 * e.g. `person.birth.date`.
 */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!isApiError(error) || error.status !== 422) return {}
  const detail = (error.body as { detail?: unknown } | null)?.detail
  const found: Record<string, string> = {}
  if (Array.isArray(detail)) {
    for (const item of detail as { loc?: unknown[]; msg?: string }[]) {
      const path = (item.loc ?? []).filter((part) => part !== 'body').join('.')
      if (path && item.msg && !found[path]) found[path] = cleanMessage(item.msg)
    }
  } else if (detail && typeof detail === 'object') {
    const { message, params } = detail as { message?: string; params?: { path?: string } }
    // `names[1].id` reads like FastAPI's `names.1.id`.
    if (params?.path && message) found[params.path.replace(/\[(\d+)\]/g, '.$1')] = message
  }
  return found
}

/** The application error `code` of a failed request (`name_form.duplicate`), else null. */
export function errorCode(error: unknown): string | null {
  if (!isApiError(error)) return null
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return null
  return (detail as { code?: string }).code ?? null
}

/** The first message of a 422, wherever it points (a body-level check has no path). */
export function validationMessage(error: unknown): string {
  if (!isApiError(error) || error.status !== 422) return ''
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (Array.isArray(detail)) {
    const first = (detail as { msg?: string }[]).find((item) => item.msg)
    return first?.msg ? cleanMessage(first.msg) : ''
  }
  if (detail && typeof detail === 'object') return (detail as { message?: string }).message ?? ''
  return ''
}

/** "Value error, start.month: Unknown month 'Mai'" → "Unknown month 'Mai'". */
function cleanMessage(message: string): string {
  return message.replace(/^Value error, /, '').replace(/^(start|end|text|calendar)(\.\w+)?: /, '')
}

/** The first message whose path contains every given part. */
export function errorAt(errors: Record<string, string>, ...parts: string[]): string {
  const key = Object.keys(errors).find((path) =>
    parts.every((part) => path.split('.').includes(part)),
  )
  return key ? errors[key]! : ''
}

/** A graph rule or family answer in words a reader can act on. */
export interface FamilyRule {
  code: string
  message: string
  /** The input the server blamed (`partner2_id`, `person_id`, `relation1`, …). */
  path: string
  /** The family the two partners already have (`family.duplicate_pair`). */
  existingFamilyId: string | null
}

const FAMILY_RULES: Record<string, string> = {
  'family.cycle': 'That would make someone their own ancestor.',
  'family.too_many_birth_parents':
    'That would give someone a third birth parent. Mark the link as adopted or foster instead.',
  'family.child_is_partner': 'A child of this family cannot also be one of its partners.',
  'family.same_partner': 'The two partners have to be two different people.',
  'family.duplicate_child': 'Already a child of this family.',
  'family.duplicate_pair': 'These two are already partners in another family.',
  'family.empty': 'A family needs a partner or a child. Delete the family instead.',
  'family.full': 'Their birth family already has two parents.',
  'family.not_a_partner': 'That family is not one of theirs.',
  'family.required': 'Choose which family the child joins.',
  'family.not_found': 'This family is no longer in the archive.',
  'family.child_not_found': 'No longer a child of this family.',
  'person.not_found': 'That person is no longer in the archive.',
}

/** A family the server kept although it is odd (a partner of their own ancestor, B-P3-2): its
 * warning, worded by the server in the member's relation language. */
export function familyWarningText(warning: { message: string }): string {
  return `Saved all the same: ${warning.message}.`
}

/** The family-rule answer (409 / 422 / 404 with an application `code`), or null for anything else. */
export function familyRule(error: unknown): FamilyRule | null {
  if (!isApiError(error)) return null
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return null
  const { code, message, params } = detail as {
    code?: string
    message?: string
    params?: { path?: string; family_id?: string }
  }
  if (!code || !(code in FAMILY_RULES)) return null
  return {
    code,
    message: FAMILY_RULES[code] ?? message ?? '',
    path: params?.path ?? '',
    existingFamilyId: code === 'family.duplicate_pair' ? (params?.family_id ?? null) : null,
  }
}
