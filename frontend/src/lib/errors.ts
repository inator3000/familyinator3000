import { isApiError } from '@inator/ui-kit/api'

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
    if (params?.path && message) found[params.path] = message
  }
  return found
}

/** "Value error, start.month: Unknown month 'Mai'" → "Unknown month 'Mai'". */
function cleanMessage(message: string): string {
  return message.replace(/^Value error, /, '').replace(/^(start|end)(\.\w+)?: /, '')
}

/** The first message whose path contains every given part. */
export function errorAt(errors: Record<string, string>, ...parts: string[]): string {
  const key = Object.keys(errors).find((path) =>
    parts.every((part) => path.split('.').includes(part)),
  )
  return key ? errors[key]! : ''
}
