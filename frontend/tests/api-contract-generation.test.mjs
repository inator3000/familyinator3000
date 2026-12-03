import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import test from 'node:test'

const productRoot = resolve(import.meta.dirname, '..', '..')
const openapi = JSON.parse(readFileSync(resolve(productRoot, 'docs', 'openapi.json'), 'utf8'))

const HTTP_METHODS = new Set(['delete', 'get', 'patch', 'post', 'put'])

// The generated client types a response only from its schema: an operation whose success
// answers JSON without one would reach the frontend as `unknown`.
test('tracked OpenAPI types every JSON success response', () => {
  let jsonOperations = 0

  for (const [path, pathItem] of Object.entries(openapi.paths)) {
    for (const [method, operation] of Object.entries(pathItem)) {
      if (!HTTP_METHODS.has(method)) continue
      const success = Object.entries(operation.responses).find(([status]) => /^2\d\d$/.test(status))
      // A redirect (single sign-on's start and callback) answers no body.
      if (!success && Object.keys(operation.responses).some((status) => /^3\d\d$/.test(status)))
        continue
      assert.ok(success, `${method.toUpperCase()} ${path} has no success response`)
      const [status, response] = success
      if (status === '204') continue
      // The provider's back-channel logout (backend-kit 2.25.0) answers 200 with no body, as
      // OpenID Connect Back-Channel Logout 1.0 says; only the provider calls it.
      if (path.endsWith('/backchannel-logout') && !response?.content) continue
      // A download answers its bytes under their own media types.
      const content = Object.values(response?.content ?? {})
      if (
        !response?.content?.['application/json'] &&
        content.length &&
        content.every((entry) => entry?.schema?.format === 'binary')
      ) {
        continue
      }
      assert.ok(
        response?.content?.['application/json']?.schema,
        `${method.toUpperCase()} ${path} has no typed JSON success schema`,
      )
      jsonOperations += 1
    }
  }

  // Not a route count: only proof that the loop above checked something.
  assert.ok(jsonOperations > 0, 'no JSON operations in the tracked OpenAPI')
})
