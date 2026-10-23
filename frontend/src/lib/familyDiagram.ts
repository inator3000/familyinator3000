import { shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type { Tree } from '../api/contracts'
import { PHONE_FAMILY_WINDOW } from './phoneFamily'
import { FAMILY_SCOPE_WINDOW, familyScope } from './treeScope'
import { usePhoneFamily } from './viewport'

/** A person's family diagram as asked for: whose, which window, and the people in it. */
export interface FamilyWindow {
  personId: string
  phone: boolean
  tree: Tree
}

/**
 * The family diagram's people for one person (the person page, the Dashboard): the family
 * card's window, or on a phone (≤ 600 px) parents, grandparents and children (PhoneFamily).
 * The page asks with `fetch` alongside its own data and shows the answer with `use`, under its
 * own guard, so the diagram never belongs to another person than the page. The window drawn
 * then always matches the width: crossing the breakpoint asks again for the other one.
 */
export function useFamilyDiagram() {
  const phone = usePhoneFamily()
  const tree = shallowRef<Tree | null>(null)
  /** Whom `tree` is for and which window it holds. */
  let held: { personId: string; phone: boolean } | null = null
  /** Bumps on every ask and every `use`: an answer to anything older is dropped. */
  let token = 0
  /** The page's newest `fetch` is still out: its `use` checks the width. */
  let out = 0

  async function ask(personId: string, onPhone: boolean): Promise<Tree> {
    if (onPhone) return api.tree({ focus: personId, ...PHONE_FAMILY_WINDOW })
    return familyScope(await api.tree({ focus: personId, ...FAMILY_SCOPE_WINDOW }))
  }

  /** The window for `personId` at the current width; nothing is shown until `use`. */
  async function fetch(personId: string): Promise<FamilyWindow> {
    const onPhone = phone.value
    const mine = ++token
    out = mine
    try {
      return { personId, phone: onPhone, tree: await ask(personId, onPhone) }
    } finally {
      if (out === mine) out = 0
    }
  }

  /** Shows a fetched window (null: none). */
  function use(window: FamilyWindow | null) {
    token++
    tree.value = window?.tree ?? null
    held = window ? { personId: window.personId, phone: window.phone } : null
    void settle()
  }

  /** Asks again when the window shown no longer matches the width. */
  async function settle() {
    if (out || !held || held.phone === phone.value) return
    const { personId } = held
    const onPhone = phone.value
    const mine = ++token
    try {
      const answer = await ask(personId, onPhone)
      if (mine !== token) return
      tree.value = answer
      held = { personId, phone: onPhone }
      void settle()
    } catch {
      // The diagram keeps what it had; the next load asks again.
    }
  }
  watch(phone, () => void settle())

  return { tree, phone, fetch, use }
}
