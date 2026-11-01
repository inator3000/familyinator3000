/**
 * A form's draft as Save reads it, to compare with what the form opened with:
 * text without its outer spaces, no local row keys (`key`), which say nothing
 * about the record, and object fields in one order, whichever built them.
 */
export function draftSnapshot(draft: unknown): string {
  return JSON.stringify(draft, (name, value: unknown) => {
    if (name === 'key') return undefined
    if (typeof value === 'string') return value.trim()
    if (value && typeof value === 'object' && !Array.isArray(value))
      return Object.fromEntries(
        Object.entries(value).sort(([one], [other]) => (one < other ? -1 : 1)),
      )
    return value
  })
}
