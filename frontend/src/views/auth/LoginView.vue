<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { SignInPage } from '@inator3000/ui-kit/v2'
import { isApiError } from '@inator3000/ui-kit/api'
import FamilyBackdrop from '../../components/auth/FamilyBackdrop.vue'
import DemoCredits from '../../components/demo/DemoCredits.vue'
import { hasCredentials, sso } from '../../api/client'
import { DEMO_RESETTING, demo, demoBannerText, isDemo, loadDemo } from '../../lib/demo'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()

// A public demo (FAMILY_DEMO=1): the form comes filled in with the shared
// account, named under it too, so a visitor only presses Sign in; there is
// no account to make. The account's name and password come from GET /demo,
// which names them only on a demo: nothing of them is in any other page.
const now = ref(new Date())
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  void loadDemo()
  timer = setInterval(() => {
    now.value = new Date()
  }, 30_000)
})
onBeforeUnmount(() => clearInterval(timer))

const shared = computed(() =>
  isDemo.value && demo.value?.username && demo.value.password
    ? { username: demo.value.username, password: demo.value.password }
    : null,
)
const notice = computed(() =>
  demo.value && isDemo.value ? demoBannerText(demo.value, now.value) : '',
)

let tried: { username: string; password: string } | null = null
function login(credentials: { username: string; password: string }) {
  tried = credentials
  return auth.login(credentials.username, credentials.password)
}
// The shared password refused: the reset is loading the seed (about a
// minute). Any other failure, or another account's, keeps the kit's words.
function errorMessage(failure: unknown): string | undefined {
  const own = shared.value
  const isShared = !!own && tried?.username === own.username && tried?.password === own.password
  return isShared && isApiError(failure) && failure.status === 401 ? DEMO_RESETTING : undefined
}
</script>

<template>
  <SignInPage
    logo-name="Family"
    description="Your family tree is waiting."
    :login="login"
    :retry-session="auth.retrySession"
    :session-error="auth.sessionError"
    :has-credentials="hasCredentials"
    :register-path="isDemo ? undefined : '/register'"
    :sso="sso"
    :initial-credentials="shared"
    :error-message="errorMessage"
  >
    <template #background><FamilyBackdrop /></template>
    <template v-if="isDemo" #footer>
      <div class="demo-sign-in" data-testid="demo-sign-in">
        <span>
          The shared account <b>{{ shared?.username }}</b> · <b>{{ shared?.password }}</b> is filled
          in: press Sign in.
        </span>
        <small>{{ notice }}</small>
        <small><DemoCredits /></small>
      </div>
    </template>
  </SignInPage>
</template>

<style scoped>
.demo-sign-in {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
}
</style>
