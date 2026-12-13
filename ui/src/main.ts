import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from '@/App.vue'
import { configureCoreRuntime } from '@/services/api-base'
import { desktopBootstrap } from '@/services/desktop-host'
import '@/styles/tokens.css'
import '@/styles/base.css'
import '@/styles/ds.css'

/**
 * 13-02: in the desktop shell the Core endpoint (loopback port from the Core
 * configuration) and the loopback token are injected before the first client
 * is created. In the browser `desktopBootstrap()` is a no-op and the build-time
 * `/api/core` base applies, exactly as before.
 */
async function bootstrap(): Promise<void> {
  const runtime = await desktopBootstrap()
  if (runtime !== null) configureCoreRuntime(runtime)
  createApp(App).use(createPinia()).mount('#app')
}

void bootstrap()
