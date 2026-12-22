import { ref, shallowRef } from 'vue'
import { requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../api/client'
import type { Tree } from '../api/contracts'
import { FAMILY_SCOPE_WINDOW, familyScope } from './treeScope'

/** A person's family diagram as asked for: whose, and the people in it, or why it is missing. */
export interface FamilyWindow {
  personId: string
  tree: Tree | null
  failure: string
}

const FAILURE = 'The family diagram could not be loaded'

/**
 * The family diagram's people for one person (the person page, the Dashboard): the family
 * card's window, the same on every width (the mini tree scrolls sideways where it is
 * wide). The page asks with `fetch` alongside its own data and shows the answer with
 * `use`, under its own guard, so the diagram never belongs to another person than the page. A
 * failed ask leaves the page standing: the family card says so, and `retry` asks again.
 */
export function useFamilyDiagram() {
  const tree = shallowRef<Tree | null>(null)
  const failure = ref('')
  const retrying = ref(false)
  /** Whom the card is for: the person the page shows. */
  let held: string | null = null
  /** Bumps on every `use` and every `retry`: an answer to anything older is dropped. */
  let token = 0

  async function ask(personId: string, request: { signal?: AbortSignal } = {}): Promise<Tree> {
    return familyScope(await api.tree({ focus: personId, ...FAMILY_SCOPE_WINDOW }, request))
  }

  /** The window for `personId`; it never fails, a failure is part of the answer. Nothing is
   * shown until `use`. */
  async function fetch(
    personId: string,
    request: { signal?: AbortSignal } = {},
  ): Promise<FamilyWindow> {
    try {
      return { personId, tree: await ask(personId, request), failure: '' }
    } catch (error) {
      return { personId, tree: null, failure: requestFailureMessage(error, FAILURE) }
    }
  }

  /** Shows a fetched window (null: none). */
  function use(window: FamilyWindow | null) {
    token++
    held = window?.personId ?? null
    tree.value = window?.tree ?? null
    failure.value = window?.failure ?? ''
    retrying.value = false
  }

  /** «Try again»: asks once more for the person shown. */
  async function retry() {
    if (!held) return
    const personId = held
    const mine = ++token
    retrying.value = true
    try {
      const answer = await ask(personId)
      if (mine !== token) return
      tree.value = answer
      failure.value = ''
    } catch (error) {
      if (mine === token) failure.value = requestFailureMessage(error, FAILURE)
    } finally {
      if (mine === token) retrying.value = false
    }
  }

  return { tree, failure, retrying, retry, fetch, use }
}
