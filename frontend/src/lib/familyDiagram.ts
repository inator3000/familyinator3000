import { shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type { Tree } from '../api/contracts'
import { PHONE_FAMILY_WINDOW } from './phoneFamily'
import { FAMILY_SCOPE_WINDOW, familyScope } from './treeScope'
import { usePhoneFamily } from './viewport'

/**
 * The family diagram's people for one person (the person page, the Dashboard): the family
 * card's window, or on a phone (≤ 600 px) parents, grandparents and children (PhoneFamily).
 * The window drawn always matches the width: crossing the breakpoint while a request is out, or
 * after it, asks again for the other one.
 */
export function useFamilyDiagram() {
  const phone = usePhoneFamily()
  const tree = shallowRef<Tree | null>(null)
  /** Whom `tree` is for and which window it holds. */
  let held: { personId: string; phone: boolean } | null = null
  let token = 0
  /** The newest load's request is still out: it checks the width itself when it answers. */
  let latestOut = false

  async function ask(personId: string, onPhone: boolean): Promise<Tree> {
    if (onPhone) return api.tree({ focus: personId, ...PHONE_FAMILY_WINDOW })
    return familyScope(await api.tree({ focus: personId, ...FAMILY_SCOPE_WINDOW }))
  }

  /** The diagram for `personId` (null: none). A failure is the caller's to report. */
  async function load(personId: string | null): Promise<void> {
    const mine = ++token
    if (!personId) {
      tree.value = null
      held = null
      latestOut = false
      return
    }
    const onPhone = phone.value
    latestOut = true
    try {
      const window = await ask(personId, onPhone)
      if (mine !== token) return
      tree.value = window
      held = { personId, phone: onPhone }
    } finally {
      // A superseded request answering late changes nothing.
      if (mine === token) latestOut = false
    }
    // The width crossed the breakpoint while the request was out.
    if (onPhone !== phone.value) await settle()
  }

  /** Asks again when the window held no longer matches the width. */
  async function settle() {
    if (latestOut || !held || held.phone === phone.value) return
    try {
      await load(held.personId)
    } catch {
      // The diagram keeps what it had; the next load asks again.
    }
  }
  watch(phone, () => void settle())

  return { tree, phone, load }
}
