<script setup lang="ts">
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { copyText } from '@/services/clipboard'
import { useToastStore } from '@/stores/toasts'

import type { ToastInput } from '@/stores/toasts'
import type { KeyValueItem } from '../types'

const props = withDefaults(defineProps<{ items: KeyValueItem[] }>(), { items: () => [] })
const toasts = useToastStore()

async function copy(item: KeyValueItem): Promise<void> {
  const copied = await copyText(item.value)
  const payload: ToastInput = copied
    ? { level: 'success', title: translate('ds.common.copied'), message: item.label }
    : { level: 'error', message: translate('ds.common.unavailable') }
  toasts.show(payload)
}
</script>

<template>
  <dl class="ds-kv">
    <div v-for="item in props.items" :key="item.label" class="ds-kv__row">
      <dt class="ds-kv__label">{{ item.label }}</dt>
      <dd class="ds-kv__value" :class="{ 'ds-kv__value--mono': item.mono }">
        <span class="ds-kv__text" :title="item.value">{{ item.value }}</span>
        <button
          v-if="item.copyable"
          type="button"
          class="ds-input-group__action ds-kv__copy"
          :aria-label="translate('ds.common.copy')"
          @click="copy(item)"
        >
          <component :is="icon('copy')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </button>
      </dd>
    </div>
  </dl>
</template>
