<script setup lang="ts">
/**
 * Authentication banner (OQ-05 / DEC-V23, API-AUTH-001).
 *
 * The Core refuses every administration request without its loopback token.
 * Instead of leaving an empty page when a 401 was observed, the shell says so
 * and links to Settings > Connection where the token can be pasted.
 */
import { computed } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { authRejected, hasEffectiveToken } from '@/services/auth-token'
import { useRouterStore } from '@/stores/router'

const router = useRouterStore()

const visible = computed(() => authRejected.value)
const description = computed(() =>
  hasEffectiveToken()
    ? translate('auth.banner.rejected')
    : translate('auth.banner.missing'),
)

function openConnectionSettings(): void {
  router.navigate('/settings/connection')
}
</script>

<template>
  <div v-if="visible" class="core-auth-banner" role="alert" data-testid="core-auth-banner">
    <component :is="icon('lock')" :size="ICON_SIZES.sm" aria-hidden="true" />
    <div class="core-auth-banner__text">
      <strong class="core-auth-banner__title">{{ translate('auth.banner.title') }}</strong>
      <span class="core-auth-banner__description">{{ description }}</span>
    </div>
    <DsButton variant="secondary" size="sm" @click="openConnectionSettings">
      {{ translate('auth.banner.action') }}
    </DsButton>
  </div>
</template>

<style scoped>
.core-auth-banner {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-height: var(--orbit-layout-control-lg);
  padding: var(--orbit-space-2) var(--orbit-space-4);
  color: var(--orbit-color-feedback-warning-fg);
  background-color: var(--orbit-color-feedback-warning-bg);
  border-bottom: var(--orbit-border-width-hairline) solid
    var(--orbit-color-feedback-warning-border);
}

.core-auth-banner__text {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--orbit-space-2);
  margin-inline-end: auto;
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}

.core-auth-banner__title {
  font-weight: var(--orbit-font-weight-medium);
}

.core-auth-banner__description {
  color: var(--orbit-color-text-secondary);
}
</style>
