<script setup lang="ts">
const props = withDefaults(
  defineProps<{
    title?: string
    collapsed?: boolean
  }>(),
  { title: '', collapsed: false },
)
</script>

<template>
  <section class="ds-panel">
    <header v-if="props.title || $slots.header" class="ds-panel__header">
      <h2 v-if="props.title" class="ds-panel__title">{{ props.title }}</h2>
      <slot name="header" />
      <div v-if="$slots.actions" class="ds-card__actions"><slot name="actions" /></div>
    </header>
    <div v-if="!props.collapsed" class="ds-panel__body">
      <slot />
    </div>
  </section>
</template>
