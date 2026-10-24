import { computed, ref, shallowRef, watch } from 'vue'
import { useStoredChoice } from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { Tree } from '../api/contracts'
import { PHONE_FAMILY_WINDOW } from './phoneFamily'
import { FAMILY_SCOPE_WINDOW, familyScope } from './treeScope'
import { usePhoneFamily } from './viewport'

/** A phone's family card shows the family (parents, grandparents and children in cards) or the
 * tree (the family's mini tree, as on a computer): Misaka 19511, the Dashboard too 19570. */
export const FAMILY_VIEWS = [
  { value: 'family', label: 'Family' },
  { value: 'tree', label: 'Tree' },
] as const
export type FamilyView = (typeof FAMILY_VIEWS)[number]['value']

/** The switch's choice, remembered on this device: one for the person page and the Dashboard. */
function useFamilyView() {
  return useStoredChoice<FamilyView>('familyinator.person.family', ['family', 'tree'], 'family')
}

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
 * `view` is the phone's «Family / Tree» switch (FamilyDiagram): Tree keeps the family card's
 * window on a phone too; turning it asks again the same way.
 */
export function useFamilyDiagram() {
  const width = usePhoneFamily()
  const view = useFamilyView()
  const cards = computed(() => view.value === 'family')
  /** The window to ask for: the cards' on a phone, unless the page asks for the tree. */
  const wanted = computed(() => width.value && cards.value)
  const tree = shallowRef<Tree | null>(null)
  /** Whether `tree` holds the cards' window: what the page draws, until the other one lands. */
  const phone = ref(false)
  /** The other window could not be loaded: the page offers «Try again» (`retry`). */
  const failure = ref('')
  const retrying = ref(false)
  /** Whom `tree` is for and which window it holds: the person the page shows. */
  let held: { personId: string; phone: boolean } | null = null
  /** Bumps on every `use` and every ask of `settle`: an answer to anything older is dropped. */
  let token = 0

  async function ask(personId: string, onPhone: boolean): Promise<Tree> {
    if (onPhone) return api.tree({ focus: personId, ...PHONE_FAMILY_WINDOW })
    return familyScope(await api.tree({ focus: personId, ...FAMILY_SCOPE_WINDOW }))
  }

  /** The window for `personId` at the current width; nothing is shown until `use`. */
  async function fetch(personId: string): Promise<FamilyWindow> {
    const onPhone = wanted.value
    return { personId, phone: onPhone, tree: await ask(personId, onPhone) }
  }

  /** Shows a fetched window (null: none), then checks it against the width. */
  function use(window: FamilyWindow | null) {
    token++
    tree.value = window?.tree ?? null
    held = window ? { personId: window.personId, phone: window.phone } : null
    phone.value = window?.phone ?? false
    failure.value = ''
    void settle()
  }

  /** Asks again, for the person shown, when the window no longer matches the width. */
  async function settle() {
    // A failure belongs to the ask that failed: going back to the shown window drops it too.
    failure.value = ''
    if (!held || held.phone === wanted.value) return
    const { personId } = held
    const onPhone = wanted.value
    const mine = ++token
    retrying.value = true
    try {
      const answer = await ask(personId, onPhone)
      // The page showed another window since, or the width crossed back: nothing to change.
      if (mine !== token || onPhone !== wanted.value) return
      tree.value = answer
      held = { personId, phone: onPhone }
      phone.value = onPhone
    } catch (error) {
      // The diagram keeps what it had and says so; «Try again», the next crossing or a load
      // asks again.
      if (mine === token && onPhone === wanted.value)
        failure.value = requestFailureMessage(error, 'The family diagram could not be loaded')
    } finally {
      if (mine === token) retrying.value = false
    }
  }
  watch(wanted, () => void settle())

  return { view, tree, phone, failure, retrying, retry: settle, fetch, use }
}
