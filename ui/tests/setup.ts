import { enableAutoUnmount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach } from 'vitest'

import { resetPreferenceFactory } from '@/stores/shell'

enableAutoUnmount(afterEach)

beforeEach(() => {
  setActivePinia(createPinia())
  resetPreferenceFactory()
  window.innerWidth = 1440
  window.innerHeight = 900
})

afterEach(() => {
  window.localStorage.clear()
})
