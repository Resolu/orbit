<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { SHELL_STATE_MESSAGES } from '@/i18n/state-messages'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { ShellState } from '@/types/shell'

const props = defineProps<{ state: ShellState }>()
const emit = defineEmits<{ retry: [] }>()

const message = computed(() => translate(SHELL_STATE_MESSAGES[props.state]))
</script>

<template>
  <div class="shell-state" :data-state="props.state">
    <!-- EMPTY-002: predictable structure skeleton during initial loading. -->
    <div
      v-if="props.state === 'loading'"
      class="shell-state__skeleton"
      role="status"
      aria-busy="true"
    >
      <span class="shell-state__label">{{ message }}</span>
      <div class="shell-state__bar" />
      <div class="shell-state__bar shell-state__bar--short" />
      <div class="shell-state__bar" />
    </div>

    <!-- ERR-002: exploitable message plus an exit/recovery action, no raw error. -->
    <div v-else-if="props.state === 'error'" class="shell-state__error" role="alert">
      <component :is="icon('error')" :size="ICON_SIZES.md" aria-hidden="true" />
      <span>{{ message }}</span>
      <button class="shell-state__retry" type="button" @click="emit('retry')">
        <component :is="icon('retry')" :size="ICON_SIZES.sm" aria-hidden="true" />
        {{ translate('state.retry') }}
      </button>
    </div>

    <div v-else-if="props.state === 'offline'" class="shell-state__notice" role="status">
      <component :is="icon('warning')" :size="ICON_SIZES.sm" aria-hidden="true" />
      <span>{{ message }}</span>
    </div>

    <div v-else class="shell-state__notice" role="status" aria-live="polite">
      <span>{{ message }}</span>
    </div>
  </div>
</template>

<style scoped>
.shell-state {
  padding: var(--orbit-space-4);
}

.shell-state__skeleton,
.shell-state__error,
.shell-state__notice {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}

.shell-state__error,
.shell-state__notice {
  flex-direction: row;
  align-items: center;
}

.shell-state__error {
  color: var(--orbit-color-feedback-error-fg);
}

.shell-state__label {
  color: var(--orbit-color-text-primary);
  font-size: var(--orbit-type-title-sm-size);
  font-weight: var(--orbit-type-title-sm-weight);
}

.shell-state__bar {
  position: relative;
  width: 100%;
  height: var(--orbit-density-row-height);
  overflow: hidden;
  background-color: var(--orbit-color-surface-primary);
  border-radius: var(--orbit-radius-sm);
}

.shell-state__bar--short {
  width: 60%;
}

.shell-state__bar::after {
  position: absolute;
  inset: 0;
  content: '';
  background: linear-gradient(to right, transparent, var(--orbit-color-surface-hover), transparent);
  animation: orbit-shimmer var(--orbit-animation-duration-slow) var(--orbit-animation-easing-linear)
    infinite;
}

.shell-state__retry {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-control-md);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-secondary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}
</style>
