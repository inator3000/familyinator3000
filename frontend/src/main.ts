import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { registerPushServiceWorker } from '@inator3000/ui-kit/v2'
import { router } from './router'
import App from './App.vue'
import './styles/tailwind.css'
import './styles/family.css'

createApp(App).use(createPinia()).use(router).mount('#app')
// The service worker that shows pushed notifications; a click opens its page here.
registerPushServiceWorker({ navigate: (path) => router.push(path) }).catch(() => undefined)
