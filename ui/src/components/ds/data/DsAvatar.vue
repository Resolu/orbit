<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { translate } from '@/i18n'

const props = withDefaults(
  defineProps<{
    name: string
    src?: string
    size?: 16 | 20 | 24 | 32
    status?: string
  }>(),
  { src: '', size: 24, status: '' },
)

const failed = ref(false)
watch(
  () => props.src,
  () => {
    failed.value = false
  },
)

const initials = computed(() =>
  props.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join(''),
)
const showImage = computed(() => Boolean(props.src) && !failed.value)
</script>

<template>
  <span
    class="ds-avatar"
    :class="`ds-avatar--${props.size}`"
    :title="
      props.status
        ? translate('ds.avatar.status', { name: props.name, state: props.status })
        : props.name
    "
    :aria-label="
      props.status
        ? translate('ds.avatar.status', { name: props.name, state: props.status })
        : props.name
    "
    role="img"
  >
    <img
      v-if="showImage"
      class="ds-avatar__image"
      :src="props.src"
      :alt="props.name"
      @error="failed = true"
    />
    <span v-else aria-hidden="true">{{ initials }}</span>
  </span>
</template>
