import {
  apiErrorCode,
  createInatorApiContext,
  createKitRoutes,
  type ApiRequestOptions,
} from '@inator3000/ui-kit/api'
import { createSsoRoutes } from '@inator3000/ui-kit/v2'
import type {
  ApiToken,
  DemoInfo,
  NameForms,
  NameSuggestions,
  NameSuggestionsQuery,
  NameTry,
  PatronymicRule,
  PatronymicRuleInput,
  SurnameRule,
  SurnameRuleInput,
  AuthTokens,
  ChildAdd,
  ChildPatch,
  ChildRemoved,
  Citation,
  CitationDeleted,
  CitationInput,
  Dashboard,
  DateRead,
  DateValue,
  DismissableSuggestion,
  EventChanges,
  EventDeleted,
  EventInput,
  EventPage,
  EventRecord,
  Family,
  FamilyDeleted,
  FamilyPatch,
  CloseFamily,
  CloseFamilyNotices,
  CloseSuggestions,
  HomePerson,
  ImportActivity,
  ImportDeleted,
  ImportEncodingInput,
  ImportStartInput,
  ImportList,
  ImportRecord,
  LoginInput,
  MapData,
  MediaChanges,
  MediaDeleted,
  MediaLinkInput,
  MediaListQuery,
  MediaPage,
  MediaRecord,
  MergeRelationChoice,
  MissingMediaDeleted,
  MissingMediaList,
  PhotosLeftOut,
  UndecidedChosen,
  UndecidedMedia,
  Person,
  PersonDeleted,
  PersonMerge,
  PersonInput,
  PersonListQuery,
  PersonPage,
  PersonPatch,
  PlaceChanges,
  PlaceDeleted,
  PlaceInput,
  PlaceListQuery,
  PlaceMerged,
  PlacePage,
  PlaceEventsPage,
  PlacePeoplePage,
  PlacePeopleQuery,
  PlaceRecord,
  PortraitInput,
  PortraitRecord,
  PreferredInput,
  RegisterInput,
  RelativeAdded,
  RelativeInput,
  Repository,
  RepositoryChanges,
  RepositoryDeleted,
  RepositoryList,
  ResearchSettingIn,
  ResearchSettings,
  SourceChanges,
  SourceDeleted,
  SourceInput,
  SourceListQuery,
  SourcePage,
  SourceRecord,
  TimelinePage,
  TimelinePeople,
  TimelinePeopleQuery,
  UndoCounts,
  TimelineQuery,
  Tree,
  TreeSettings,
  TreeSettingsPatch,
  TreeQuery,
  TreePath,
  TreePathQuery,
  UpcomingPage,
  UpcomingQuery,
  UpcomingSettings,
  UpcomingSettingsPatch,
  NameSettings,
  NameSettingsPatch,
  User,
} from './contracts'

export type * from './contracts'

// Browser refresh sessions are host-only cookies, so the application API is
// intentionally same-origin in production and through Vite's development proxy.
const BASE = '/api'

const apiContext = createInatorApiContext({
  baseUrl: BASE,
  storageNamespace: 'familyinator',
  // The kit names the viewer's zone (X-Timezone: chosen in Settings →
  // Preferences, else the browser's) on every request: "today" on the server
  // (upcoming dates, ages, living, today's place names) is the date there.
  session: {
    timeoutMs: 15_000,
    paths: ['/auth/me', '/auth/logout', '/auth/revoke-all'],
  },
  // The API's images (photos, thumbnails, account and workspace pictures) load
  // through the transport with its credentials; an archive's grid keeps more
  // thumbnails than the kit's default. clearTokens releases them.
  images: { maxCached: 400 },
})
export const {
  transport,
  workspaceStore,
  images,
  hasCredentials,
  restoreSession,
  setTokensFromResponse,
  logoutSession,
  revokeAllSessions,
} = apiContext

export function clearTokens() {
  apiContext.clearTokens()
}

// While an import or undo runs the archive is read-only: a write answers 409
// `import.in_progress`. Whoever listens (the archive's import store) hears of it.
let archiveReadOnlyListener: (() => void) | null = null

export function onArchiveReadOnly(listener: (() => void) | null) {
  archiveReadOnlyListener = listener
}

/** Tell the listener a request found the archive it was sent for read-only. The answer may
 * come after a switch: then it says nothing about the archive in use. */
export function archiveFoundReadOnly(
  archive: ReturnType<typeof workspaceStore.getActiveWorkspaceId>,
) {
  if (archive === workspaceStore.getActiveWorkspaceId()) archiveReadOnlyListener?.()
}

async function request<T>(path: string, init: ApiRequestOptions = {}): Promise<T> {
  const archive = workspaceStore.getActiveWorkspaceId()
  try {
    return await transport.request<T>(path, init)
  } catch (error) {
    if (apiErrorCode(error) === 'import.in_progress') archiveFoundReadOnly(archive)
    throw error
  }
}

/** The global search's request (`createApiSearchSource`): the session, the
 * workspace and the archive's read-only notice like every other call. */
export const searchRequest = <T>(route: string, init: ApiRequestOptions): Promise<T> =>
  request<T>(route, init)

// backend-kit's own routes come typed from ui-kit: `/auth/me` and `/invites` without
// workspace context, `/tokens` bound to the active workspace. The type arguments hold the
// kit's copy of both models to this backend's contract.
export const kit = createKitRoutes<User, ApiToken>(transport)
// Single sign-on (backend-kit's oidc routes): the sign-in button, Settings → Account's
// linked identities and Settings → Registration's provider. Instance-wide, no workspace.
// Off (no button) until the server's OIDC_ISSUER and OIDC_CLIENT_ID are set.
export const sso = createSsoRoutes(transport)

export type GedcomVersion = '7.0' | '5.5.1'

/** The file name a download's Content-Disposition gives (``filename*`` first). */
function attachmentName(response: Response): string {
  const header = response.headers.get('content-disposition') ?? ''
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (encoded) return decodeURIComponent(encoded[1]!)
  const plain = /filename="([^"]+)"/i.exec(header)
  return plain?.[1] ?? 'familyinator.ged'
}

export const api = {
  register: (data: RegisterInput) =>
    request<AuthTokens>('/auth/register', {
      method: 'POST',
      json: data,
      auth: false,
      workspace: false,
    }),
  login: (data: LoginInput) =>
    request<AuthTokens>('/auth/login', {
      method: 'POST',
      json: data,
      auth: false,
      workspace: false,
    }),
  // Public, before sign-in: the demo's notice and its filled-in sign-in form.
  demo: () => request<DemoInfo>('/demo', { auth: false, workspace: false }),
  people: (query: PersonListQuery, init: ApiRequestOptions = {}) =>
    request<PersonPage>('/people', { ...init, query }),
  person: (id: string, init: ApiRequestOptions = {}) => request<Person>(`/people/${id}`, init),
  createPerson: (data: PersonInput) => request<Person>('/people', { method: 'POST', json: data }),
  updatePerson: (id: string, data: PersonPatch) =>
    request<Person>(`/people/${id}`, { method: 'PATCH', json: data }),
  deletePerson: (id: string) => request<PersonDeleted>(`/people/${id}`, { method: 'DELETE' }),
  /** What merging `id` into `into` would do, changing nothing. */
  previewPersonMerge: (id: string, into: string, init: ApiRequestOptions = {}) =>
    request<PersonMerge>(`/people/${id}/merge-preview`, {
      ...init,
      method: 'POST',
      json: { into },
    }),
  /** Research's "Not a duplicate": the pair is never suggested again. */
  notDuplicate: (id: string, other: string) =>
    request<Person>(`/people/${id}/not-duplicate`, { method: 'POST', json: { other } }),
  /** "Not needed" ("Keep unknown"): the person's suggestion of that kind is never shown again. */
  notNeeded: (id: string, kind: DismissableSuggestion) =>
    request<Person>(`/people/${id}/not-needed`, { method: 'POST', json: { kind } }),
  mergePerson: (id: string, into: string, relations: MergeRelationChoice[] = []) =>
    request<PersonMerge>(`/people/${id}/merge`, {
      method: 'POST',
      json: relations.length ? { into, relations } : { into },
    }),
  addRelative: (id: string, data: RelativeInput) =>
    request<RelativeAdded>(`/people/${id}/relatives`, { method: 'POST', json: data }),
  tree: (query: TreeQuery, init: ApiRequestOptions = {}) =>
    request<Tree>('/tree', { ...init, query }),
  /** How `to` is related to `from` and the chain of people between them. */
  treePath: (query: TreePathQuery, init: ApiRequestOptions = {}) =>
    request<TreePath>('/tree/path', { ...init, query }),
  homePerson: (init: ApiRequestOptions = {}) => request<HomePerson>('/me/home-person', init),
  setHomePerson: (personId: string) =>
    request<HomePerson>('/me/home-person', { method: 'PUT', json: { person_id: personId } }),
  /** The caller's own Close family in this archive; nobody else sees it. */
  closeFamily: (init: ApiRequestOptions = {}) => request<CloseFamily>('/me/close-family', init),
  addCloseFamily: (personIds: string[]) =>
    request<CloseFamily>('/me/close-family', { method: 'POST', json: { person_ids: personIds } }),
  removeCloseFamily: (personId: string) =>
    request<CloseFamily>(`/me/close-family/${personId}`, { method: 'DELETE' }),
  /** Your own Close family notices in this archive: Remind ahead (0 is Off). */
  closeFamilyNotices: (init: ApiRequestOptions = {}) =>
    request<CloseFamilyNotices>('/me/close-family/notices', init),
  setCloseFamilyNotices: (remindAhead: CloseFamilyNotices['remind_ahead']) =>
    request<CloseFamilyNotices>('/me/close-family/notices', {
      method: 'PUT',
      json: { remind_ahead: remindAhead },
    }),
  /** The Home person's nearest relatives not in the Close family yet; adds nothing. */
  closeSuggestions: (init: ApiRequestOptions = {}) =>
    request<CloseSuggestions>('/me/close-family/suggestions', init),
  treeSettings: (init: ApiRequestOptions = {}) => request<TreeSettings>('/me/tree-settings', init),
  updateTreeSettings: (data: TreeSettingsPatch, init: ApiRequestOptions = {}) =>
    request<TreeSettings>('/me/tree-settings', { ...init, method: 'PATCH', json: data }),
  dashboard: (init: ApiRequestOptions = {}) => request<Dashboard>('/dashboard', init),
  /** Birthdays, wedding and death anniversaries from today through the next `days` - 1 days. */
  upcoming: (query: UpcomingQuery, init: ApiRequestOptions = {}) =>
    request<UpcomingPage>('/upcoming', { ...init, query }),
  /** The family's events by date; the person defaults to the home person, scope to ancestors. */
  timeline: (query: TimelineQuery, init: ApiRequestOptions = {}) =>
    request<TimelinePage>('/timeline', { ...init, query }),
  /** The lifespans of the people in scope, by generation from the focus. */
  timelinePeople: (query: TimelinePeopleQuery, init: ApiRequestOptions = {}) =>
    request<TimelinePeople>('/timeline/people', { ...init, query }),
  event: (id: string, init: ApiRequestOptions = {}) => request<EventPage>(`/events/${id}`, init),
  createEvent: (data: EventInput) =>
    request<EventRecord>('/events', { method: 'POST', json: data }),
  updateEvent: (id: string, data: EventChanges) =>
    request<EventRecord>(`/events/${id}`, { method: 'PATCH', json: data }),
  deleteEvent: (id: string) => request<EventDeleted>(`/events/${id}`, { method: 'DELETE' }),
  setPreferredEvent: (id: string, data: PreferredInput) =>
    request<EventRecord>(`/events/${id}/preferred`, { method: 'POST', json: data }),
  /** The normalised form of a typed date, or the parser's 422. */
  previewDate: (data: DateValue, init: ApiRequestOptions = {}) =>
    request<DateRead>('/dates/preview', { ...init, method: 'POST', json: data }),
  family: (id: string, init: ApiRequestOptions = {}) => request<Family>(`/families/${id}`, init),
  updateFamily: (id: string, data: FamilyPatch) =>
    request<Family>(`/families/${id}`, { method: 'PATCH', json: data }),
  deleteFamily: (id: string) => request<FamilyDeleted>(`/families/${id}`, { method: 'DELETE' }),
  addChild: (id: string, data: ChildAdd) =>
    request<Family>(`/families/${id}/children`, { method: 'POST', json: data }),
  updateChild: (id: string, personId: string, data: ChildPatch) =>
    request<Family>(`/families/${id}/children/${personId}`, { method: 'PATCH', json: data }),
  removeChild: (id: string, personId: string) =>
    request<ChildRemoved>(`/families/${id}/children/${personId}`, { method: 'DELETE' }),
  nameForms: (init: ApiRequestOptions = {}) => request<NameForms>('/name-forms', init),
  researchSettings: (init: ApiRequestOptions = {}) =>
    request<ResearchSettings>('/research-settings', init),
  updateResearchSettings: (data: ResearchSettingIn) =>
    request<ResearchSettings>('/research-settings', { method: 'PATCH', json: data }),
  upcomingSettings: (init: ApiRequestOptions = {}) =>
    request<UpcomingSettings>('/upcoming-settings', init),
  updateUpcomingSettings: (data: UpcomingSettingsPatch) =>
    request<UpcomingSettings>('/upcoming-settings', { method: 'PATCH', json: data }),
  nameSettings: (init: ApiRequestOptions = {}) => request<NameSettings>('/name-settings', init),
  updateNameSettings: (data: NameSettingsPatch) =>
    request<NameSettings>('/name-settings', { method: 'PATCH', json: data }),
  createPatronymicRule: (data: PatronymicRuleInput) =>
    request<PatronymicRule>('/name-forms/patronymics', { method: 'POST', json: data }),
  updatePatronymicRule: (id: string, data: Partial<PatronymicRuleInput>) =>
    request<PatronymicRule>(`/name-forms/patronymics/${id}`, { method: 'PATCH', json: data }),
  deletePatronymicRule: (id: string) =>
    request<{ ok: boolean }>(`/name-forms/patronymics/${id}`, { method: 'DELETE' }),
  createSurnameRule: (data: SurnameRuleInput) =>
    request<SurnameRule>('/name-forms/surnames', { method: 'POST', json: data }),
  updateSurnameRule: (id: string, data: Partial<SurnameRuleInput>) =>
    request<SurnameRule>(`/name-forms/surnames/${id}`, { method: 'PATCH', json: data }),
  deleteSurnameRule: (id: string) =>
    request<{ ok: boolean }>(`/name-forms/surnames/${id}`, { method: 'DELETE' }),
  /** What the rules make of one word: as a father's name, a surname and a patronymic. */
  tryName: (name: string, init: ApiRequestOptions = {}) =>
    request<NameTry>('/name-forms/try', { ...init, query: { name } }),
  /** The add form's chips for a new relative of `id`; nothing is written. */
  nameSuggestions: (id: string, query: NameSuggestionsQuery, init: ApiRequestOptions = {}) =>
    request<NameSuggestions>(`/people/${id}/name-suggestions`, { ...init, query }),
  repositories: (init: ApiRequestOptions = {}) => request<RepositoryList>('/repositories', init),
  updateRepository: (id: string, data: RepositoryChanges) =>
    request<Repository>(`/repositories/${id}`, { method: 'PATCH', json: data }),
  /** Its sources stay, without a repository. */
  deleteRepository: (id: string) =>
    request<RepositoryDeleted>(`/repositories/${id}`, { method: 'DELETE' }),
  sources: (query: SourceListQuery, init: ApiRequestOptions = {}) =>
    request<SourcePage>('/sources', { ...init, query }),
  source: (id: string, init: ApiRequestOptions = {}) =>
    request<SourceRecord>(`/sources/${id}`, init),
  createSource: (data: SourceInput) =>
    request<SourceRecord>('/sources', { method: 'POST', json: data }),
  updateSource: (id: string, data: SourceChanges) =>
    request<SourceRecord>(`/sources/${id}`, { method: 'PATCH', json: data }),
  /** A cited source is 409 `source.cited` unless its citations go with it — exactly the
   * `citations` the confirm named; another count now is 409 too. */
  deleteSource: (id: string, citations: number) =>
    request<SourceDeleted>(`/sources/${id}`, {
      method: 'DELETE',
      query: citations ? { with_citations: true, citations } : undefined,
    }),
  createCitation: (data: CitationInput) =>
    request<Citation>('/citations', { method: 'POST', json: data }),
  deleteCitation: (id: string) =>
    request<CitationDeleted>(`/citations/${id}`, { method: 'DELETE' }),
  places: (query: PlaceListQuery, init: ApiRequestOptions = {}) =>
    request<PlacePage>('/places', { ...init, query }),
  place: (id: string, init: ApiRequestOptions = {}) => request<PlaceRecord>(`/places/${id}`, init),
  /** The rows after a place page's own (its cursors). */
  placeEvents: (id: string, query: { cursor?: string }, init: ApiRequestOptions = {}) =>
    request<PlaceEventsPage>(`/places/${id}/events`, { ...init, query }),
  placePeople: (id: string, query: PlacePeopleQuery, init: ApiRequestOptions = {}) =>
    request<PlacePeoplePage>(`/places/${id}/people`, { ...init, query }),
  /** The Map page: pins, the photos it can show, places without coordinates, the tiles. */
  mapPlaces: (init: ApiRequestOptions = {}) => request<MapData>('/map/places', init),
  createPlace: (data: PlaceInput) =>
    request<PlaceRecord>('/places', { method: 'POST', json: data }),
  updatePlace: (id: string, data: PlaceChanges) =>
    request<PlaceRecord>(`/places/${id}`, { method: 'PATCH', json: data }),
  /** 409 `place.in_use` while events, sources or places inside use it. */
  deletePlace: (id: string) => request<PlaceDeleted>(`/places/${id}`, { method: 'DELETE' }),
  /** What merging `id` into `into` would do, changing nothing. */
  previewPlaceMerge: (id: string, into: string, init: ApiRequestOptions = {}) =>
    request<PlaceMerged>(`/places/${id}/merge-preview`, {
      ...init,
      method: 'POST',
      json: { into },
    }),
  /** Moves everything of the place to `into` and deletes it; its links open `into`. */
  mergePlace: (id: string, into: string) =>
    request<PlaceMerged>(`/places/${id}/merge`, { method: 'POST', json: { into } }),
  media: (query: MediaListQuery, init: ApiRequestOptions = {}) =>
    request<MediaPage>('/media', { ...init, query }),
  mediaItem: (id: string, init: ApiRequestOptions = {}) =>
    request<MediaRecord>(`/media/${id}`, init),
  updateMedia: (id: string, data: MediaChanges) =>
    request<MediaRecord>(`/media/${id}`, { method: 'PATCH', json: data }),
  /** With its links, its files and the portraits cut from it. */
  deleteMedia: (id: string) => request<MediaDeleted>(`/media/${id}`, { method: 'DELETE' }),
  linkMedia: (id: string, data: MediaLinkInput) =>
    request<MediaRecord>(`/media/${id}/links`, { method: 'POST', json: data }),
  unlinkMedia: (id: string, linkId: string) =>
    request<MediaRecord>(`/media/${id}/links/${linkId}`, { method: 'DELETE' }),
  setPortrait: (personId: string, data: PortraitInput) =>
    request<PortraitRecord>(`/people/${personId}/portrait`, { method: 'PUT', json: data }),
  deletePortrait: (personId: string) =>
    request<{ ok: boolean }>(`/people/${personId}/portrait`, { method: 'DELETE' }),
  imports: (init: ApiRequestOptions = {}) => request<ImportList>('/imports', init),
  importActivity: (init: ApiRequestOptions = {}) =>
    request<ImportActivity>('/imports/active', init),
  /** The whole archive as GEDCOM (a GEDZIP / ZIP with the photos, their locations removed unless
   * kept); the file and its name. */
  /** One page of the files an export leaves out; `after`: the page before. */
  photosLeftOut: (after: string | null, keepLocations: boolean, init: ApiRequestOptions = {}) =>
    request<PhotosLeftOut>('/export/photos-left-out', {
      ...init,
      query: { ...(after ? { after } : {}), keep_locations: keepLocations },
    }),
  exportGedcom: async ({
    version,
    withMedia,
    keepLocations = false,
  }: {
    version: GedcomVersion
    withMedia: boolean
    keepLocations?: boolean
  }) => {
    const response = await request<Response>('/export/gedcom', {
      query: { version, with_media: withMedia, keep_locations: withMedia && keepLocations },
      responseType: 'response',
    })
    return { blob: await response.blob(), name: attachmentName(response) }
  },
  importJob: (id: string, init: ApiRequestOptions = {}) =>
    request<ImportRecord>(`/imports/${id}`, init),
  /** Read a previewed file again in another character set (null: detect). */
  importEncoding: (id: string, data: ImportEncodingInput) =>
    request<ImportRecord>(`/imports/${id}/encoding`, { method: 'POST', json: data }),
  /** Start a previewed import; `data` picks the claims where its families disagree. */
  startImport: (id: string, data?: ImportStartInput) =>
    request<ImportRecord>(`/imports/${id}/start`, {
      method: 'POST',
      ...(data ? { json: data } : {}),
    }),
  cancelImport: (id: string) => request<ImportRecord>(`/imports/${id}/cancel`, { method: 'POST' }),
  undoCounts: (id: string, init: ApiRequestOptions = {}) =>
    request<UndoCounts>(`/imports/${id}/undo`, init),
  undoImport: (id: string) => request<ImportRecord>(`/imports/${id}/undo`, { method: 'POST' }),
  discardImport: (id: string) => request<ImportDeleted>(`/imports/${id}`, { method: 'DELETE' }),
  missingMedia: (init: ApiRequestOptions = {}) => request<MissingMediaList>('/missing-media', init),
  /** Photos whose name fits several missing files, and the paths each may be. */
  undecidedMedia: (init: ApiRequestOptions = {}) =>
    request<UndecidedMedia>('/missing-media/undecided', init),
  /** Which missing files the photo is; none leaves it in Photos, linked to nobody. */
  chooseUndecidedMedia: (id: string, entryIds: string[]) =>
    request<UndecidedChosen>(`/missing-media/undecided/${id}`, {
      method: 'POST',
      json: { entry_ids: entryIds },
    }),
  /** Forget one missing file: the entry and where it was shown. */
  deleteMissingMedia: (id: string) =>
    request<MissingMediaDeleted>(`/missing-media/${id}`, { method: 'DELETE' }),
  /** Forget every missing file of the archive. */
  deleteAllMissingMedia: () => request<MissingMediaDeleted>('/missing-media', { method: 'DELETE' }),
}
