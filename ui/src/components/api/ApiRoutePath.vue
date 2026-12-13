<script setup lang="ts">
/**
 * Mono route path with **central** truncation and a copy action
 * (TYPO-007, CUI-107, KV-002). The head shrinks with an ellipsis while the
 * last segment stays visible — the discriminating part of a route.
 */
import { computed, onUnmounted, ref } from 'vue'

import { translate } from '@/i18n'
import { copyText } from '@/services/clipboard'

const props = defineProps<{ path: string }>()

const copied = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

const parts = computed(() => {
  const value = props.path
  const index = value.lastIndexOf('/')
  if (index <= 0 || index === value.length - 1) return { head: value, tail: '' }
  return { head: value.slice(0, index), tail: value.slice(index) }
})

async function copy(): Promise<void> {
  const done = await copyText(props.path)
  if (!done) return
  copied.value = true
  if (timer !== null) clearTimeout(timer)
  timer = setTimeout(() => {
    copied.value = false
  }, 1500)
}

onUnmounted(() => {
  if (timer !== null) clearTimeout(timer)
})
</script>

<template>
  <span class="api-path" :title="props.path">
    <span class="api-path__head">{{ parts.head }}</span>
    <span class="api-path__tail">{{ parts.tail }}</span>
    <button
      type="button"
      class="api-path__copy"
      :aria-label="copied ? translate('ds.common.copied') : translate('ds.common.copy')"
      @click.stop="copy"
    >
      {{ copied ? '✓' : '⧉' }}
    </button>
  </span>
</template>

<style scoped>
.api-path {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  min-width: 0;
  gap: var(--orbit-space-half);
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-md-size);
  color: var(--orbit-color-text-primary);
}

.api-path__head {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.api-path__tail {
  flex-shrink: 0;
  white-space: nowrap;
}

.api-path__copy {
  flex-shrink: 0;
  border: none;
  background: transparent;
  color: var(--orbit-color-text-muted);
  cursor: pointer;
  font-size: var(--orbit-type-mono-md-size);
}

.api-path__copy:hover,
.api-path__copy:focus-visible {
  color: var(--orbit-color-text-primary);
}
</style>
