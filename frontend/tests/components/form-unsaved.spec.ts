// Misaka 20820: an edit form asks before it throws typed changes away. Escape,
// the dim area and Cancel ask "Discard changes?" once something was changed, and
// close at once when nothing was, when it was changed back, or after a save.
import { flushPromises, mount } from '@vue/test-utils'
import { NDialogProvider, NMessageProvider } from 'naive-ui'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type Component, defineComponent, h, nextTick, ref } from 'vue'

const api = vi.hoisted(() => ({
  homePerson: vi.fn(async () => ({ person: { id: 'someone' } })),
  people: vi.fn(async () => ({ items: [], total: 3, next_cursor: null, has_more: false })),
  person: vi.fn(),
  nameSuggestions: vi.fn(async () => ({ given: [], patronymic: [], surname: [] })),
  createPerson: vi.fn(async () => ({ id: 'new-person' })),
  addRelative: vi.fn(),
  updatePerson: vi.fn(async () => ({ id: 'hanna' })),
  family: vi.fn(),
  createEvent: vi.fn(async () => ({ id: 'new-event' })),
  updateEvent: vi.fn(async () => ({ id: 'event' })),
  createPlace: vi.fn(async () => ({ id: 'new-place' })),
  updatePlace: vi.fn(async () => ({ id: 'place' })),
  places: vi.fn(async () => ({ items: [], total: 0, next_cursor: null, has_more: false })),
  placeSearch: vi.fn(async () => ({ items: [] })),
  createSource: vi.fn(async () => ({ id: 'new-source' })),
  updateSource: vi.fn(async () => ({ id: 'source' })),
  repositories: vi.fn(async () => ({ items: [] })),
  sources: vi.fn(async () => ({ items: [], total: 0, next_cursor: null, has_more: false })),
  updateMedia: vi.fn(async () => ({ id: 'media' })),
  linkMedia: vi.fn(async () => ({ id: 'media' })),
  setPortrait: vi.fn(async () => ({ media_id: 'media' })),
  nameForms: vi.fn(async () => ({ patronymics: [], surnames: [] })),
  createSurnameRule: vi.fn(async () => ({ id: 'rule' })),
}))
vi.mock('../../src/api/client', async (original) => {
  const real = await original<typeof import('../../src/api/client')>()
  return { ...real, api: { ...real.api, ...api } }
})
const upload = vi.hoisted(() => ({ file: vi.fn() }))
vi.mock('../../src/lib/media', async (original) => {
  const real = await original<typeof import('../../src/lib/media')>()
  return { ...real, uploadFile: upload.file }
})

import { Select as FormSelect } from '@inator/ui-kit/v2'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import CropEditor from '../../src/components/CropEditor.vue'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import EventDrawer from '../../src/components/EventDrawer.vue'
import FamilyEditorDrawer from '../../src/components/FamilyEditorDrawer.vue'
import MediaEditDrawer from '../../src/components/MediaEditDrawer.vue'
import MediaLinkDrawer from '../../src/components/MediaLinkDrawer.vue'
import NameFormsCard from '../../src/components/NameFormsCard.vue'
import PlaceDrawer from '../../src/components/PlaceDrawer.vue'
import SourceDrawer from '../../src/components/SourceDrawer.vue'
import UploadDrawer from '../../src/components/UploadDrawer.vue'
import { signInAs } from '../support/signIn'
import { pressOutside } from '../support/modal'
import { sorochyntsi } from '../support/placesUi'
import { sourceS1 } from '../support/sources'

const PERSON_ID = '01a1556d-0000-7000-8000-0000000000a1'

const hanna = {
  id: PERSON_ID,
  display_name: 'Hanna Kovalenko',
  portrait_url: null,
  sex: 'female',
  living_override: null,
  living_derived: null,
  biography: 'Teacher',
  names: [
    {
      id: 'n1',
      type: 'birth',
      given: 'Hanna',
      patronymic: null,
      surname: 'Kovalenko',
      prefix: null,
      suffix: null,
      nickname: null,
      note: null,
      citations: [],
    },
  ],
  events: [],
  relatives: { families: [] },
}

const wedding = {
  id: 'media',
  kind: 'photo',
  title: 'Wedding, Lubny, 1947',
  date: null,
  place: null,
  description: null,
  content_type: 'image/jpeg',
  width: 2400,
  height: 1600,
  thumbnail_url: '/api/media/media/thumbnail',
  preview_url: null,
  links: [],
}

const summary = (id: string, given: string) => ({
  id,
  display_name: `${given} Kovalenko`,
  names: [{ given, surname: 'Kovalenko' }],
  given,
  surname: 'Kovalenko',
  sex: 'unknown',
  portrait_url: null,
  lifespan: null,
})
const family = {
  id: 'family',
  partner1: summary('petro', 'Petro'),
  partner2: null,
  kind: 'married',
  note: null,
  children: [],
  marriage: null,
  divorce: null,
  ended: false,
  events: [],
  warnings: [],
}

const show = ref(false)
let wrapper: ReturnType<typeof mount> | undefined
let exposed: { open?: (request?: object) => void; isOpen?: boolean } | null = null

beforeEach(() => {
  setActivePinia(createPinia())
  signInAs('owner')
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  exposed = null
  show.value = false
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

/** The form as the app has it: inside the providers, with its own `show`. */
async function mountForm(form: Component, props: Record<string, unknown> = {}) {
  const Host = defineComponent({
    setup: () => () =>
      h(NDialogProvider, null, () =>
        h(NMessageProvider, null, () =>
          h(form as never, {
            ...props,
            ref: (instance: unknown) => (exposed = instance as typeof exposed),
            show: show.value,
            'onUpdate:show': (value: boolean) => (show.value = value),
          }),
        ),
      ),
  })
  wrapper = mount(Host, { attachTo: document.body })
  show.value = true
  await nextTick()
  await flushPromises()
}

function field(label: string): HTMLInputElement | HTMLTextAreaElement {
  const found = [...document.body.querySelectorAll<HTMLInputElement>('input, textarea')].find(
    (node) =>
      node.getAttribute('aria-label') === label || node.getAttribute('placeholder') === label,
  )
  if (!found) throw new Error(`no ${label} field`)
  return found
}

async function type(label: string, value: string) {
  const input = field(label)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

async function pressEscape() {
  const native = [...document.querySelectorAll('dialog[open]')].at(-1)
  if (native) {
    native.dispatchEvent(new Event('cancel', { cancelable: true }))
    await flushPromises()
    return
  }
  const target = document.activeElement ?? document.body
  target.dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
  )
  await flushPromises()
}

function button(label: string) {
  const found = [...document.body.querySelectorAll('button')].filter(
    (node) => !node.closest('dialog:not([open])') && node.textContent?.trim() === label,
  )
  if (!found.length) throw new Error(`no ${label} button`)
  return found.at(-1)!
}

async function click(label: string) {
  const native = Boolean(document.querySelector('dialog.ik-confirm[open]'))
  // A real click follows the native dialog's opening animation.
  if (native) await new Promise((resolve) => setTimeout(resolve, 300))
  button(label).click()
  await flushPromises()
  if (native && (label === 'Keep editing' || label === 'Discard')) {
    await vi.waitFor(() => expect(question()).toBeNull())
  }
}

const question = () =>
  document
    .querySelector(
      '.inator-confirm-dialog__title, dialog.ik-confirm[open] > .ik-confirm__panel > .ik-confirm__title',
    )
    ?.textContent?.trim() ?? null

interface Form {
  name: string
  open: () => Promise<void>
  /** The field to type into, what it holds as the form opens, and a change to it. */
  label: string
  was: string
  now: string
  /** The form's way out without saving. */
  cancel?: string
  /** The rest a save needs, and its button. */
  beforeSave?: () => Promise<void>
  save?: string
  saved?: () => unknown
}

const forms: Form[] = [
  {
    name: 'Add person',
    open: () => mountForm(AddPersonDrawer, { target: { anchor: null, relation: null } }),
    label: 'e.g. Mykola',
    was: '',
    now: 'Mykola',
    cancel: 'Cancel',
    save: 'Save',
    saved: () => api.createPerson,
  },
  {
    name: 'Edit person',
    open: () => mountForm(EditPersonDrawer, { person: hanna }),
    label: 'e.g. Hanna',
    was: 'Hanna',
    now: 'Ganna',
    cancel: 'Cancel',
    save: 'Save',
    saved: () => api.updatePerson,
  },
  {
    name: 'Event',
    open: async () => {
      await mountForm(EventDrawer, { person: hanna })
      exposed?.open?.({ type: 'birth' })
      await flushPromises()
    },
    label: 'Fitter, Red Army, …',
    was: '',
    now: 'Teacher',
    cancel: 'Cancel',
    save: 'Save event',
    saved: () => api.createEvent,
  },
  {
    name: 'Add place',
    open: () => mountForm(PlaceDrawer, { place: null }),
    label: 'Place note',
    was: '',
    now: 'By the river',
    cancel: 'Cancel',
  },
  {
    name: 'Edit place',
    open: () => mountForm(PlaceDrawer, { place: sorochyntsi() }),
    label: 'Latitude',
    was: String(sorochyntsi().latitude ?? ''),
    now: '49.5',
    cancel: 'Cancel',
    beforeSave: () => type('Longitude', '33.6'),
    save: 'Save place',
    saved: () => api.updatePlace,
  },
  {
    name: 'Add source',
    open: () => mountForm(SourceDrawer, { source: null }),
    label: 'Source title',
    was: '',
    now: 'Metric book',
    cancel: 'Cancel',
    save: 'Add source',
    saved: () => api.createSource,
  },
  {
    name: 'Edit source',
    open: () => mountForm(SourceDrawer, { source: sourceS1() }),
    label: 'Source title',
    was: sourceS1().title,
    now: 'Metric book',
    cancel: 'Cancel',
    save: 'Save source',
    saved: () => api.updateSource,
  },
  {
    name: 'Edit media',
    open: () => mountForm(MediaEditDrawer, { media: wedding }),
    label: 'Title',
    was: wedding.title,
    now: 'Wedding',
    cancel: 'Cancel',
    save: 'Save',
    saved: () => api.updateMedia,
  },
  {
    name: 'Link to…',
    open: () => mountForm(MediaLinkDrawer, { media: wedding }),
    label: 'Search people',
    was: '',
    now: 'Hanna',
  },
  {
    name: 'Edit family',
    open: () => {
      api.family.mockResolvedValue(family)
      return mountForm(FamilyEditorDrawer, { familyId: 'family' }).then(() => click('Link a child'))
    },
    label: 'Search people',
    was: '',
    now: 'Hanna',
    cancel: 'Done',
  },
  {
    name: 'Name form rule',
    open: async () => {
      await mountForm(NameFormsCard)
      await click('Edit name forms')
      const add = [...document.body.querySelectorAll('button')].filter((node) =>
        node.textContent?.includes('Add'),
      )
      add.at(-1)!.click()
      await flushPromises()
    },
    label: 'Masculine ending',
    was: '',
    now: 'ський',
    cancel: 'Cancel',
    beforeSave: () => type('Feminine ending', 'ська'),
    save: 'Save',
    saved: () => api.createSurnameRule,
  },
]

/** Open, for each form, and for the rule editor over its popup. */
const isOpen = (form: Form) => {
  try {
    if (form.name === 'Name form rule') return !!field(form.label)
    return form.name === 'Event' ? exposed?.isOpen === true : show.value
  } catch {
    return false
  }
}

describe.each(forms)('unsaved changes in $name', (form) => {
  it('closes at once when nothing was changed', async () => {
    await form.open()
    await pressEscape()
    expect(question()).toBeNull()
    expect(isOpen(form)).toBe(false)
  })

  it('closes at once when the change was taken back', async () => {
    await form.open()
    await type(form.label, form.now)
    await type(form.label, form.was)
    await pressEscape()
    expect(question()).toBeNull()
    expect(isOpen(form)).toBe(false)
  })

  it('asks on Escape; Keep editing keeps what was typed', async () => {
    await form.open()
    await type(form.label, form.now)
    await pressEscape()
    expect(question()).toBe('Discard changes?')
    expect(isOpen(form)).toBe(true)

    await click('Keep editing')
    expect(isOpen(form)).toBe(true)
    expect(field(form.label).value).toBe(form.now)
  })

  it('asks on a press outside; Discard closes it', async () => {
    await form.open()
    await type(form.label, form.now)
    pressOutside()
    await flushPromises()
    expect(question()).toBe('Discard changes?')

    await click('Discard')
    expect(isOpen(form)).toBe(false)
  })

  if (form.cancel) {
    it(`asks on ${form.cancel}`, async () => {
      await form.open()
      await type(form.label, form.now)
      await click(form.cancel!)
      expect(question()).toBe('Discard changes?')
      expect(isOpen(form)).toBe(true)
    })
  }

  if (form.save) {
    it('closes without asking once saved', async () => {
      await form.open()
      await type(form.label, form.now)
      await form.beforeSave?.()
      await click(form.save!)
      expect(form.saved!()).toHaveBeenCalledOnce()
      expect(question()).toBeNull()
      expect(isOpen(form)).toBe(false)
    })
  }
})

describe('what is not a change of the user', () => {
  const cited = {
    id: 'c1',
    source: { id: 's1', label: 'S1', title: 'Metric book', kind: 'church_record' },
    page: 'ark. 45',
    quality: 'primary',
    excerpt: null,
    note: null,
  }

  it('an event as it was recorded, with its date, people and evidence', async () => {
    const birth = {
      id: 'e1',
      type: 'birth',
      custom_type: null,
      date: {
        qualifier: 'about',
        calendar: 'gregorian',
        start: { year: 1946, month: null, day: null },
        end: null,
        phrase: null,
        display: 'abt. 1946',
      },
      place: null,
      place_text: 'Lubny',
      description: null,
      note: 'From the family',
      participants: [
        { role: 'principal', person_id: PERSON_ID, family_id: null, display_name: 'Hanna' },
        { role: 'witness', person_id: 'petro', family_id: null, display_name: 'Petro' },
      ],
      citations: [cited],
      media: [],
    }
    await mountForm(EventDrawer, { person: { ...hanna, events: [birth] } })
    exposed?.open?.({ eventId: 'e1' })
    await flushPromises()
    expect(exposed?.isOpen).toBe(true)
    await pressEscape()
    expect(question()).toBeNull()
    expect(exposed?.isOpen).toBe(false)
  })

  it('a name as it was recorded, with its evidence', async () => {
    const [name] = hanna.names
    await mountForm(EditPersonDrawer, {
      person: { ...hanna, names: [{ ...name, citations: [cited] }] },
    })
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('a suggestion the person form opened with', async () => {
    await mountForm(EditPersonDrawer, { person: hanna, prefill: { patronymic: 'Petrivna' } })
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('the other parent the add form picks once the families are in', async () => {
    api.person.mockResolvedValue({
      ...hanna,
      relatives: {
        families: [
          { family_id: 'f1', partner: summary('petro', 'Petro'), children: [], ended: false },
        ],
      },
    })
    await mountForm(AddPersonDrawer, {
      target: { anchor: { id: PERSON_ID, name: 'Hanna' }, relation: 'child' },
    })
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('«this is me», on by itself for the first person of an empty archive', async () => {
    api.homePerson.mockResolvedValueOnce({ person: null } as never)
    api.people.mockResolvedValueOnce({
      items: [],
      total: 0,
      next_cursor: null,
      has_more: false,
    })
    await mountForm(AddPersonDrawer, { target: { anchor: null, relation: null } })
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('spaces around nothing', async () => {
    await mountForm(SourceDrawer, { source: null })
    await type('Source title', '   ')
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })
})

describe('what was typed outside the form’s own fields', () => {
  it('a place typed into the picker and not picked', async () => {
    await mountForm(MediaEditDrawer, { media: wedding })
    const search = document.body.querySelector<HTMLInputElement>('input[aria-label*="place" i]')
    if (!search) throw new Error('no place search')
    search.value = 'Lubny'
    search.dispatchEvent(new Event('input'))
    await flushPromises()
    await pressEscape()
    expect(question()).toBe('Discard changes?')
  })

  it('the warning a saved relative leaves on the sheet closes without asking', async () => {
    api.person.mockResolvedValue(hanna)
    api.addRelative.mockResolvedValue({
      person: { id: 'new-person' },
      family: { warnings: ['partner_is_ancestor'] },
    })
    await mountForm(AddPersonDrawer, {
      target: { anchor: { id: PERSON_ID, name: 'Hanna' }, relation: 'partner' },
    })
    await type('e.g. Mykola', 'Mykola')
    await click('Save')
    expect(button('Close')).toBeTruthy()
    await click('Close')
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })
})

describe('new evidence in the family editor', () => {
  const withChild = {
    ...family,
    children: [
      {
        person: summary('iryna', 'Iryna'),
        position: 0,
        relation1: 'birth',
        relation2: 'birth',
        citations: [],
      },
    ],
  }

  it('asks on Done once a source is picked; nothing before', async () => {
    api.family.mockResolvedValue(withChild)
    await mountForm(FamilyEditorDrawer, { familyId: 'family' })
    await pressEscape()
    expect(question()).toBeNull()
    show.value = true
    await flushPromises()

    await click('Evidence')
    await click('Add evidence')
    await click('New source')
    await click('Done')
    expect(question()).toBe('Discard changes?')
    await click('Keep editing')
    expect(show.value).toBe(true)
  })
})

describe('the portrait crop', () => {
  async function open() {
    await mountForm(CropEditor, {
      media: wedding,
      person: { id: PERSON_ID, name: 'Hanna' },
    })
  }
  async function nudge(key: string) {
    document.body
      .querySelector('.fam-crop__box')!
      .dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }))
    await flushPromises()
  }

  it('closes at once when the square did not move, or was moved back', async () => {
    await open()
    await nudge('ArrowRight')
    await nudge('ArrowLeft')
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('asks on Escape and on Cancel once the square moved', async () => {
    await open()
    await nudge('ArrowRight')
    await pressEscape()
    expect(question()).toBe('Discard changes?')
    await click('Keep editing')
    expect(show.value).toBe(true)
    await click('Cancel')
    expect(question()).toBe('Discard changes?')
    await click('Discard')
    await vi.waitFor(() => expect(show.value).toBe(false))
  })
})

describe('an upload', () => {
  const unloadAsks = () => {
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    return event.defaultPrevented
  }

  it('closes without asking while files go on, and leaving the page asks', async () => {
    upload.file.mockReturnValue(new Promise(() => {}))
    await mountForm(UploadDrawer)
    expect(unloadAsks()).toBe(false)

    const input = document.body.querySelector<HTMLInputElement>('input[type="file"]')!
    Object.defineProperty(input, 'files', {
      value: [new File(['x'], 'wedding.jpg', { type: 'image/jpeg' })],
      configurable: true,
    })
    input.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(upload.file).toHaveBeenCalledOnce()
    expect(unloadAsks()).toBe(true)

    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
    expect(unloadAsks()).toBe(true)
  })

  it('leaving the page does not ask once the files are stored', async () => {
    upload.file.mockResolvedValue({ id: 'media' })
    await mountForm(UploadDrawer)
    const input = document.body.querySelector<HTMLInputElement>('input[type="file"]')!
    Object.defineProperty(input, 'files', {
      value: [new File(['x'], 'wedding.jpg', { type: 'image/jpeg' })],
      configurable: true,
    })
    input.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(unloadAsks()).toBe(false)
  })
})

// Every part of a form a change can be lost in, each on its own: a part left out of
// what the form compares would close with no question.
function dialogButton(words: string) {
  const found = [...document.body.querySelectorAll('button')].filter((node) =>
    node.textContent?.trim().includes(words),
  )
  if (!found.length) throw new Error(`no button with ${words}`)
  return found.at(-1)!
}
async function press(words: string) {
  dialogButton(words).click()
  await flushPromises()
}
async function pressNamed(label: string) {
  const found = document.body.querySelector<HTMLElement>(`button[aria-label="${label}"]`)
  if (!found) throw new Error(`no ${label} button`)
  found.click()
  await flushPromises()
}
async function segment(label: string) {
  const found = [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].find(
    (node) => node.textContent?.trim() === label || node.textContent?.includes(`With ${label}`),
  )
  if (!found) throw new Error(`no ${label} option`)
  found.click()
  await flushPromises()
}
async function choose(label: string, value: string) {
  const select = wrapper!
    .findAllComponents(FormSelect)
    .find((item) => item.find('select').attributes('aria-label') === label)
  if (!select) throw new Error(`no ${label} select`)
  select.vm.$emit('update:modelValue', value)
  await flushPromises()
}
const SEARCH_WAIT = 300
/** A place typed into a picker, and nothing picked. */
async function typePlace(label: string) {
  await type(label, 'Lubny')
}
/** A place searched for and picked. */
async function pickPlace(label: string) {
  api.places.mockResolvedValue({
    items: [
      { id: 'lubny', type: 'settlement', name: 'Lubny', full_name: 'Lubny', other_names: [] },
    ],
    total: 1,
    next_cursor: null,
    has_more: false,
  } as never)
  await type(label, 'Lubny')
  await new Promise((resolve) => setTimeout(resolve, SEARCH_WAIT))
  await flushPromises()
  await press('Lubny')
}
/** A person searched for and picked. */
async function pickPerson(add: string) {
  api.people.mockResolvedValue({
    items: [summary('ostap', 'Ostap')],
    total: 1,
    next_cursor: null,
    has_more: false,
  } as never)
  await press(add)
  await type('Search people', 'Ostap')
  await new Promise((resolve) => setTimeout(resolve, SEARCH_WAIT))
  await flushPromises()
  await press('Ostap Kovalenko')
}
const write = (label: string) => () => type(label, 'Змінено')

const twoFamilies = {
  ...hanna,
  relatives: {
    families: [
      { family_id: 'f1', partner: summary('petro', 'Petro'), children: [], ended: false },
      { family_id: 'f2', partner: summary('ostap', 'Ostap'), children: [], ended: false },
    ],
  },
}

async function openNewChild() {
  api.person.mockResolvedValue(twoFamilies)
  await mountForm(AddPersonDrawer, {
    target: { anchor: { id: PERSON_ID, name: 'Hanna' }, relation: 'child' },
  })
}
async function openEvent(request: object = { type: 'birth' }, person: object = twoFamilies) {
  await mountForm(EventDrawer, { person })
  exposed?.open?.(request)
  await flushPromises()
}
const openPerson = () => mountForm(EditPersonDrawer, { person: hanna })
const openPlace = () => mountForm(PlaceDrawer, { place: sorochyntsi() })
const openSource = () => mountForm(SourceDrawer, { source: sourceS1() })
const openMedia = () => mountForm(MediaEditDrawer, { media: wedding })
async function openRule(which: 'patronymic' | 'surname') {
  await mountForm(NameFormsCard)
  await click('Edit name forms')
  const add = [...document.body.querySelectorAll('button')].filter((node) =>
    node.textContent?.includes('Add'),
  )
  add.at(which === 'patronymic' ? -2 : -1)!.click()
  await flushPromises()
}

const parts: [string, () => Promise<void>, Record<string, () => Promise<unknown>>][] = [
  [
    'Add relative',
    openNewChild,
    {
      relation: () => segment('Parent'),
      who: () => segment('Existing person'),
      'other parent': () => choose('Other parent', 'new-without-partner'),
      'given name': write('e.g. Mykola'),
      patronymic: write('e.g. Petrovych'),
      surname: write('e.g. Kovalenko'),
      sex: () => segment('Male'),
      born: write('Born'),
      died: write('Died'),
      'birth place picked': () => pickPlace('Search birth place'),
      'death place picked': () => pickPlace('Search death place'),
      'birth place typed': () => typePlace('Search birth place'),
      'death place typed': () => typePlace('Search death place'),
      'a new place named': () => press('New place').then(write('New place name')),
      'a new place put inside another': () =>
        press('New place').then(() => pickPlace('Search inside which place')),
      living: () => segment('Deceased'),
      'child relation': () => segment('Adopted'),
    },
  ],
  [
    'Edit person',
    openPerson,
    {
      'name type': () => choose('Name type', 'married'),
      'given name': write('e.g. Hanna'),
      patronymic: write('e.g. Ivanivna'),
      surname: write('e.g. Shevchuk'),
      prefix: () => press('More: prefix').then(write('e.g. Rev.')),
      suffix: () => press('More: prefix').then(write('e.g. Jr.')),
      nickname: () => press('More: prefix').then(write('e.g. Hanusia')),
      note: () => press('More: prefix').then(write('Where this name comes from')),
      'a new name': () => press('Add name'),
      evidence: async () => {
        await press('Sources for this name')
        await press('Cite a source')
        await press('New source')
      },
      sex: () => segment('Male'),
      living: () => segment('Deceased'),
      biography: write('What the family remembers: work, moves, stories'),
    },
  ],
  [
    'Event',
    openEvent,
    {
      type: () => choose('Event type', 'death'),
      date: write('Date'),
      'place picked': () => pickPlace('Search place'),
      'place typed': () => typePlace('Search place'),
      'place as written': write('Place as written in the record'),
      description: write('Fitter, Red Army, …'),
      note: write('What the record or the family says'),
      'a principal added': () => pickPerson('Add principal'),
      'someone else added': () => pickPerson('Add person'),
      'a person searched for': async () => {
        await press('Add person')
        await type('Search people', 'Hanna')
      },
      evidence: async () => {
        await press('Cite a source')
        await press('New source')
      },
    },
  ],
  ['Custom event', () => openEvent({ type: 'custom' }), { 'its name': write('e.g. Name day') }],
  ['Family event', () => openEvent({ familyId: 'f1' }), { 'the family': () => segment('Ostap') }],
  [
    'Edit place',
    openPlace,
    {
      type: () => choose('Place type', 'region'),
      name: write('Name 1'),
      language: write('Name 1 language'),
      'in use from': write('Name 1 in use from'),
      'in use until': write('Name 1 in use until'),
      'names reordered': () => pressNamed('Move name 2 up'),
      'a name removed': () => pressNamed('Remove name 1'),
      'a new name': () => press('Add name'),
      'a jurisdiction removed': () => pressNamed('Remove jurisdiction 1'),
      'a jurisdiction changed': () =>
        press('Change jurisdiction 1').then(() => pickPlace('Jurisdiction 1: search places')),
      'a jurisdiction from': write('Jurisdiction 1 from'),
      'a jurisdiction until': write('Jurisdiction 1 until'),
      latitude: write('Latitude'),
      longitude: write('Longitude'),
      note: write('Place note'),
    },
  ],
  [
    'Edit source',
    openSource,
    {
      title: write('Source title'),
      kind: () => choose('Source kind', 'book'),
      author: write('Author'),
      repository: () => segment('None'),
      'call number': write('Call number'),
      date: write('Source date'),
      'place typed': () => typePlace('Search place'),
      'place as written': write('Source place as written'),
      link: write('Link'),
      note: write('Source note'),
    },
  ],
  [
    'Add source',
    () => mountForm(SourceDrawer, { source: null }),
    {
      'place picked': () => pickPlace('Search place'),
      'place typed': () => typePlace('Search place'),
    },
  ],
  [
    'Edit media',
    openMedia,
    {
      title: write('Title'),
      kind: () => segment('Scan'),
      date: write('Date'),
      'place picked': () => pickPlace('Search place'),
      'place typed': () => typePlace('Search place'),
      description: write('Description'),
    },
  ],
  [
    'Patronymic rule',
    () => openRule('patronymic'),
    {
      kind: () => segment('Ends with'),
      'father’s name': write('Father’s given name'),
      son: write('Son’s form'),
      daughter: write('Daughter’s form'),
    },
  ],
  [
    'Surname rule',
    () => openRule('surname'),
    {
      masculine: write('Masculine ending'),
      feminine: write('Feminine ending'),
    },
  ],
]

describe.each(parts)('a change in one part of %s', (_name, open, changes) => {
  it.each(Object.entries(changes))('%s asks', async (_part, change) => {
    await open()
    await change()
    await pressEscape()
    expect(question()).toBe('Discard changes?')
  })
})

describe('«this is me» where it is offered', () => {
  async function open(total: number) {
    api.homePerson.mockResolvedValueOnce({ person: null } as never)
    api.people.mockResolvedValueOnce({ items: [], total, next_cursor: null, has_more: false })
    await mountForm(AddPersonDrawer, { target: { anchor: null, relation: null } })
  }
  async function toggle() {
    const found = document.body.querySelector<HTMLElement>('[role="switch"]')
    if (!found) throw new Error('no switch')
    found.click()
    await flushPromises()
  }

  it.each([
    ['off, on an empty archive', 0],
    ['on, on an archive with people', 3],
  ])('turned %s asks', async (_name, total) => {
    await open(total)
    await toggle()
    await pressEscape()
    expect(question()).toBe('Discard changes?')
  })

  it('turned and turned back asks nothing', async () => {
    await open(3)
    await toggle()
    await toggle()
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })
})

describe('text the form no longer holds', () => {
  it('a place typed, then its picker gone with the fields around it', async () => {
    await openNewChild()
    await typePlace('Search birth place')
    await segment('Existing person')
    await segment('New person')
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('a person search, then back to a new person', async () => {
    await openNewChild()
    await segment('Existing person')
    await type('Search people', 'Iv')
    await segment('New person')
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('a person search still on the sheet asks', async () => {
    await openNewChild()
    await segment('Existing person')
    await type('Search people', 'Iv')
    await pressEscape()
    expect(question()).toBe('Discard changes?')
  })

  it('an other parent searched for, then back to the default', async () => {
    await openNewChild()
    const select = wrapper!
      .findAllComponents(FormSelect)
      .find((item) => item.find('select').attributes('aria-label') === 'Other parent')
    const opening = select!.props('modelValue') as string
    await choose('Other parent', 'someone-else')
    await type('Search the other parent', 'Iv')
    await choose('Other parent', opening)
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it.each([
    [
      'another parent searched for',
      async () => {
        await segment('Child')
        await choose('Other parent', 'someone-else')
        await type('Search the other parent', 'Iv')
      },
    ],
    [
      'a child adopted',
      async () => {
        await segment('Child')
        await segment('Adopted')
      },
    ],
    [
      'a parent adopted',
      async () => {
        await segment('Parent')
        await segment('Adopted')
      },
    ],
  ])('%s, then the relation back to a partner', async (_name, change) => {
    api.person.mockResolvedValue(twoFamilies)
    await mountForm(AddPersonDrawer, {
      target: { anchor: { id: PERSON_ID, name: 'Hanna' }, relation: 'partner' },
    })
    await change()
    await segment('Spouse')
    await pressEscape()
    expect(question()).toBeNull()
    expect(show.value).toBe(false)
  })

  it('a person search put away with Done', async () => {
    await openEvent()
    await press('Add person')
    await type('Search people', 'Iv')
    await click('Done')
    await pressEscape()
    expect(question()).toBeNull()
    expect(exposed?.isOpen).toBe(false)
  })
})
