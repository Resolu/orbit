<script setup lang="ts">
const props = withDefaults(defineProps<{ label?: string }>(), { label: '' })
</script>

<template>
  <div
    class="ds-form"
    :aria-label="props.label || undefined"
    :role="props.label ? 'group' : undefined"
  >
    <slot />
  </div>
</template>
