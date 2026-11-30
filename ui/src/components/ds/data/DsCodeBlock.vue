<script setup lang="ts">
import { onUnmounted, ref } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { copyText } from '@/services/clipboard'

import { DS_BEHAVIOUR } from '../constants'

const props = withDefaults(defineProps<{ code: string; language?: string }>(), { language: '' })

const copied = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

async function copy(): Promise<void> {
  const ok = await copyText(props.code)
  copied.value = ok
  if (timer !== null) clearTimeout(timer)
  if (ok) {
    timer = setTimeout(() => {
      copied.value = false
    }, DS_BEHAVIOUR.copiedFeedbackMs)
  }
}

onUnmounted(() => {
  if (timer !== null) clearTimeout(timer)
})
</script>

<template>
  <div class="ds-code">
    <div class="ds-code__header">
      <span v-if="props.language" class="ds-code__language">
        {{ translate('ds.code.language', { language: props.language }) }}
      </span>
      <button
        type="button"
        class="ds-input-group__action ds-code__copy"
        :aria-label="translate('ds.code.copy')"
        @click="copy"
      >
        <component :is="icon(copied ? 'check' : 'copy')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>
    </div>
    <pre class="ds-code__body"><code>{{ props.code }}</code></pre>
  </div>
</template>
