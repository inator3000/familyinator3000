import type { KitInvite } from '@inator/ui-kit/api'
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
 * kit's copy of the invite to this backend's contract. Nothing imports it: it only has
 * to compile.
 * @public
 */
export const sameInvite: KitInvite = {} as Component<'InviteOut'>
