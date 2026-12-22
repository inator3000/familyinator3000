import type { KitInvite, KitWorkspaceDetail } from '@inator3000/ui-kit/api'
import type { components, paths } from './generated/openapi'

type Component<Name extends keyof components['schemas']> = components['schemas'][Name]
type Operation<Path extends keyof paths, Method extends keyof paths[Path]> = Exclude<
  paths[Path][Method],
  undefined
>

type JsonContent<Response> = Response extends {
  content: {
    'application/json': infer Body
  }
}
  ? Body
  : never

type SuccessJson<Path extends keyof paths, Method extends keyof paths[Path]> =
  Operation<Path, Method> extends {
    responses: infer Responses
  }
    ? Responses extends { 200: infer Response }
      ? JsonContent<Response>
      : Responses extends { 201: infer Response }
        ? JsonContent<Response>
        : never
    : never

type JsonRequest<Path extends keyof paths, Method extends keyof paths[Path]> =
  Operation<Path, Method> extends {
    requestBody: {
      content: {
        'application/json': infer Body
      }
    }
  }
    ? Body
    : never

export type AuthTokens = SuccessJson<'/api/auth/login', 'post'>
export type LoginInput = JsonRequest<'/api/auth/login', 'post'>
export type RegisterInput = JsonRequest<'/api/auth/register', 'post'>

// The generated schema is open (`[key: string]: unknown`), which would let a misspelled
// field compile. Keep the declared fields only.
type DeclaredFields<T> = {
  [Key in keyof T as string extends Key ? never : Key]: T[Key]
}
export type User = DeclaredFields<Component<'AuthMeOut'>>
export type ApiToken = DeclaredFields<Component<'WorkspaceApiTokenOut'>>
/**
 * `createKitRoutes` takes no type argument for invites, so this line is what holds the
 * kit's copy of the invite to this backend's contract. Invites are stored hashed: the
 * list answers `code: null`, which the kit's routes hand on as `''`. Nothing imports
 * it: it only has to compile.
 * @public
 */
export const sameInvite: KitInvite = {} as Omit<Component<'HashedInviteOut'>, 'code'> & {
  code: string
}
/** `GET /workspaces/{id}`: the kit's detail and what the archive holds (`contents`). */
export type WorkspaceDetail = DeclaredFields<Component<'FamilyWorkspaceDetailOut'>>
export type WorkspaceContents = DeclaredFields<Component<'WorkspaceContentsOut'>>
// GET /demo: whether this is a public demo (FAMILY_DEMO=1), its next reset,
// the shared account and where the demo's data comes from.
export type DemoInfo = DeclaredFields<Component<'DemoOut'>>
/**
 * Holds the kit's copy of the workspace detail (`createKitRoutes().workspaces.detail`) to
 * this backend's contract; it only has to compile.
 * @public
 */
export const sameWorkspaceDetail: KitWorkspaceDetail = {} as WorkspaceDetail

type Query<Path extends keyof paths> = paths[Path] extends {
  get: { parameters: { query?: infer Q } }
}
  ? NonNullable<Q>
  : never

export type Vital = Component<'VitalOut'>
export type OtherName = Component<'OtherNameOut'>
export type Sex = Component<'Sex'>
export type ChildRelation = Component<'ChildRelation'>
export type RelativeKind = Component<'RelativeKind'>
export type PersonSummary = Component<'PersonSummaryOut'>
export type PersonListItem = Component<'PersonListItemOut'>

export type LivingDerived = Component<'LivingDerivedOut'>
export type OldestLine = Component<'OldestLineOut'>
export type Person = SuccessJson<'/api/people/{person_id}', 'get'>
export type Name = Component<'NameOut'>
export type NameType = Component<'NameType'>
export type PersonPatch = JsonRequest<'/api/people/{person_id}', 'patch'>
export type PersonEvent = Component<'PersonEventOut'>
/** A research suggestion as the server finds it: what it is about (the words are ours). */
export type ResearchItem = Component<'SuggestionOut'>
export type SuggestionKind = Component<'SuggestionKind'>
export type SuggestionGroup = Component<'SuggestionGroup'>
export type ResearchSettings = SuccessJson<'/api/research-settings', 'get'>
export type ResearchSettingIn = JsonRequest<'/api/research-settings', 'patch'>
export type DismissableSuggestion = Component<'DismissableSuggestion'>
export type PartnerFamily = Component<'PartnerFamilyOut'>
export type Sibling = Component<'SiblingOut'>
export type StepParent = Component<'StepParentOut'>
export type StepChild = Component<'StepChildOut'>
export type PersonPage = SuccessJson<'/api/people', 'get'>
export type PersonListQuery = Query<'/api/people'>
/** The Dashboard's to-do rows that open as a list of people. */
export type ResearchList = NonNullable<PersonListQuery['research']>
export type PersonInput = JsonRequest<'/api/people', 'post'>
export type RelativeInput = JsonRequest<'/api/people/{person_id}/relatives', 'post'>
export type RelativeAdded = SuccessJson<'/api/people/{person_id}/relatives', 'post'>
export type PersonDeleted = SuccessJson<'/api/people/{person_id}', 'delete'>
/** A person merge, done or previewed: the person that stays and what moved. */
export type PersonMerge = SuccessJson<'/api/people/{person_id}/merge', 'post'>
export type MergeRelationChoice = Component<'MergeRelationChoiceIn'>
export type MergeRelationConflict = Component<'MergeRelationConflictOut'>
export type Tree = SuccessJson<'/api/tree', 'get'>
export type TreePerson = Component<'TreePersonOut'>
export type TreeQuery = Query<'/api/tree'>
export type Kinship = Component<'KinshipOut'>
export type TreePath = SuccessJson<'/api/tree/path', 'get'>
export type TreePathLink = Component<'TreePathLinkOut'>
export type TreePathQuery = Query<'/api/tree/path'>
export type HomePerson = SuccessJson<'/api/me/home-person', 'get'>
export type CloseFamily = SuccessJson<'/api/me/close-family', 'get'>
export type CloseSuggestions = SuccessJson<'/api/me/close-family/suggestions', 'get'>
export type CloseFamilyNotices = SuccessJson<'/api/me/close-family/notices', 'get'>
export type CloseSuggestion = Component<'CloseSuggestionOut'>
export type TreeMode = Component<'TreeMode'>
export type TreeSettings = SuccessJson<'/api/me/tree-settings', 'get'>
export type TreeSettingsPatch = JsonRequest<'/api/me/tree-settings', 'patch'>
export type Dashboard = SuccessJson<'/api/dashboard', 'get'>
export type UpcomingPage = SuccessJson<'/api/upcoming', 'get'>
export type UpcomingQuery = Query<'/api/upcoming'>
export type Upcoming = Component<'UpcomingOut'>
export type UpcomingSettings = SuccessJson<'/api/upcoming-settings', 'get'>
export type UpcomingSettingsPatch = JsonRequest<'/api/upcoming-settings', 'patch'>
export type NameSettings = SuccessJson<'/api/name-settings', 'get'>
export type NameSettingsPatch = JsonRequest<'/api/name-settings', 'patch'>
export type EventType = Component<'EventType'>
export type ParticipantRole = Component<'ParticipantRole'>
export type ParticipantInput = Component<'ParticipantIn'>
export type EventInput = JsonRequest<'/api/events', 'post'>
export type EventChanges = JsonRequest<'/api/events/{event_id}', 'patch'>
export type EventRecord = SuccessJson<'/api/events', 'post'>
/** An event as its own page shows it: with each family taking part and its partners. */
export type EventPage = SuccessJson<'/api/events/{event_id}', 'get'>
export type EventDeleted = SuccessJson<'/api/events/{event_id}', 'delete'>
export type PreferredInput = JsonRequest<'/api/events/{event_id}/preferred', 'post'>
export type DateValue = Component<'DateIn'>
export type DateRead = Component<'DateOut'>
export type DateQualifier = Component<'DateQualifier'>
export type FamilyKind = Component<'FamilyKind'>
export type Family = SuccessJson<'/api/families/{family_id}', 'get'>
export type FamilyMember = Component<'FamilyMemberOut'>
export type FamilyPatch = JsonRequest<'/api/families/{family_id}', 'patch'>
export type FamilyDeleted = SuccessJson<'/api/families/{family_id}', 'delete'>
export type ChildAdd = JsonRequest<'/api/families/{family_id}/children', 'post'>
export type ChildPatch = JsonRequest<'/api/families/{family_id}/children/{person_id}', 'patch'>
export type ChildRemoved = SuccessJson<'/api/families/{family_id}/children/{person_id}', 'delete'>
export type Repository = Component<'RepositoryOut'>
export type RepositoryChanges = JsonRequest<'/api/repositories/{repository_id}', 'patch'>
export type RepositoryDeleted = SuccessJson<'/api/repositories/{repository_id}', 'delete'>
export type RepositoryList = SuccessJson<'/api/repositories', 'get'>
export type SourceSummary = Component<'SourceSummaryOut'>
export type SourcePage = SuccessJson<'/api/sources', 'get'>
export type SourceListQuery = Query<'/api/sources'>
export type SourceSort = Component<'SourceSort'>
export type SourceRecord = SuccessJson<'/api/sources/{source_id}', 'get'>
export type SourceInput = JsonRequest<'/api/sources', 'post'>
export type SourceChanges = JsonRequest<'/api/sources/{source_id}', 'patch'>
export type SourceDeleted = SuccessJson<'/api/sources/{source_id}', 'delete'>
export type SourceRef = Component<'SourceRefOut'>
export type Citation = Component<'CitationOut'>
export type CitationInput = JsonRequest<'/api/citations', 'post'>
export type CitationDeleted = SuccessJson<'/api/citations/{citation_id}', 'delete'>
export type PlaceType = Component<'PlaceType'>
export type PlaceAt = Component<'PlaceAtOut'>
export type PlaceRef = Component<'PlaceRefOut'>
export type PlaceSummary = Component<'PlaceSummaryOut'>
export type PlacePage = SuccessJson<'/api/places', 'get'>
export type PlaceListQuery = Query<'/api/places'>
export type PlaceSort = Component<'PlaceSort'>
export type PlaceCoordinates = Component<'PlaceCoordinates'>
export type PlaceRecord = SuccessJson<'/api/places/{place_id}', 'get'>
export type PlaceEventsPage = SuccessJson<'/api/places/{place_id}/events', 'get'>
export type PlacePeoplePage = SuccessJson<'/api/places/{place_id}/people', 'get'>
export type PlacePeopleQuery = Query<'/api/places/{place_id}/people'>
export type MapData = SuccessJson<'/api/map/places', 'get'>
export type MapPlace = Component<'MapPlaceOut'>
export type MapPhoto = Component<'MapPhotoOut'>
export type MapTiles = Component<'MapTilesOut'>
export type PlaceInput = JsonRequest<'/api/places', 'post'>
export type PlaceChanges = JsonRequest<'/api/places/{place_id}', 'patch'>
export type PlaceDeleted = SuccessJson<'/api/places/{place_id}', 'delete'>
/** A place merge, done or previewed: the place that stays and what moved. */
export type PlaceMerged = SuccessJson<'/api/places/{place_id}/merge', 'post'>
export type TimelineScope = Component<'TimelineScope'>
export type TimelineOrder = Component<'TimelineOrder'>
export type TimelinePage = SuccessJson<'/api/timeline', 'get'>
export type TimelineQuery = Query<'/api/timeline'>
export type TimelinePeople = SuccessJson<'/api/timeline/people', 'get'>
export type TimelinePeopleQuery = Query<'/api/timeline/people'>
export type Lifespan = Component<'LifespanOut'>
export type MediaKind = Component<'MediaKind'>
export type MediaSort = Component<'MediaSort'>
export type MediaSummary = Component<'MediaSummaryOut'>
export type MediaRecord = SuccessJson<'/api/media/{media_id}', 'get'>
export type MediaPage = SuccessJson<'/api/media', 'get'>
export type MediaListQuery = Query<'/api/media'>
export type MediaChanges = JsonRequest<'/api/media/{media_id}', 'patch'>
export type MediaDeleted = SuccessJson<'/api/media/{media_id}', 'delete'>
export type MediaUploaded = SuccessJson<'/api/media', 'post'>
export type MediaRef = Component<'MediaRefOut'>
export type MediaLink = Component<'MediaLinkOut'>
export type MediaLinkInput = JsonRequest<'/api/media/{media_id}/links', 'post'>
export type MediaLinkChanges = JsonRequest<'/api/media/{media_id}/links/{link_id}', 'patch'>
export type Box = Component<'BoxOut'>
export type PortraitInput = JsonRequest<'/api/people/{person_id}/portrait', 'put'>
export type PortraitRecord = SuccessJson<'/api/people/{person_id}/portrait', 'put'>
export type ImportRecord = SuccessJson<'/api/imports/{import_id}', 'get'>
/** Whether an import or undo runs now: the archive is read-only meanwhile. */
export type ImportActivity = SuccessJson<'/api/imports/active', 'get'>
export type ImportChanges = Component<'ImportChangesOut'>
export type ImportList = SuccessJson<'/api/imports', 'get'>
export type ImportPreview = Component<'ImportPreviewOut'>
export type ImportStatus = Component<'ImportStatus'>
export type ImportEncodingInput = JsonRequest<'/api/imports/{import_id}/encoding', 'post'>
export type ImportStartInput = Component<'ImportStartIn'>
export type ImportRelationConflict = Component<'ImportRelationConflictOut'>
export type UndoCounts = SuccessJson<'/api/imports/{import_id}/undo', 'get'>
export type ImportDeleted = SuccessJson<'/api/imports/{import_id}', 'delete'>
export type PhotosLeftOut = SuccessJson<'/api/export/photos-left-out', 'get'>
export type LeftOutPhoto = PhotosLeftOut['photos'][number]
export type MissingMediaList = SuccessJson<'/api/missing-media', 'get'>
export type MissingMediaItem = MissingMediaList['items'][number]
export type MissingTarget = MissingMediaItem['targets'][number]
export type UndecidedMedia = SuccessJson<'/api/missing-media/undecided', 'get'>
export type MissingChoice = UndecidedMedia['names'][number]['choices'][number]
export type UndecidedChosen = SuccessJson<'/api/missing-media/undecided/{media_id}', 'post'>
export type MissingMediaDeleted = SuccessJson<'/api/missing-media', 'delete'>
export type AttachResult = Component<'AttachOut'>

export type NameForms = SuccessJson<'/api/name-forms', 'get'>
export type PatronymicRule = Component<'PatronymicRuleOut'>
export type PatronymicRuleInput = JsonRequest<'/api/name-forms/patronymics', 'post'>
export type SurnameRule = Component<'SurnameRuleOut'>
export type SurnameRuleInput = JsonRequest<'/api/name-forms/surnames', 'post'>
export type NameTry = SuccessJson<'/api/name-forms/try', 'get'>
export type NameSuggestions = SuccessJson<'/api/people/{person_id}/name-suggestions', 'get'>
export type NameHint = Component<'NameHintOut'>
export type NameSuggestionsQuery = Query<'/api/people/{person_id}/name-suggestions'>
