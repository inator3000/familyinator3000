// The summary a ZIP export carries in its comment (backend `exports/files.py`
// `summary`): whether photo locations were removed, and which photos stayed out
// of the ZIP because their location could not be removed safely.

const END_OF_DIRECTORY = 0x06054b50
// The end record is 22 bytes, then a comment of at most 65 535.
const TAIL = 22 + 0xffff

/** The ZIP's comment ('' when the blob is no ZIP or has none). */
export async function zipComment(blob: Blob): Promise<string> {
  const tail = new Uint8Array(await blob.slice(Math.max(0, blob.size - TAIL)).arrayBuffer())
  const view = new DataView(tail.buffer)
  for (let at = tail.length - 22; at >= 0; at -= 1) {
    if (view.getUint32(at, true) !== END_OF_DIRECTORY) continue
    const length = view.getUint16(at + 20, true)
    if (at + 22 + length !== tail.length) continue
    return new TextDecoder().decode(tail.subarray(at + 22))
  }
  return ''
}

export interface LeftOut {
  count: number
  /** As the comment names them; a very long list stops at «…». */
  names: string[]
}

/** The photos the export left out; `null` when it left none out. */
export function photosLeftOut(comment: string): LeftOut | null {
  const [head, ...names] = comment.split('\n')
  const found = /(\d+) photos? left out because/.exec(head ?? '')
  return found ? { count: Number(found[1]), names } : null
}
