<script setup lang="ts">
import { computed } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import { translate } from '@/i18n'
import type { IconName } from '@/icons/registry'
import { useNavigationStore } from '@/stores/navigation'

const props = withDefaults(
  defineProps<{
    title: string
    description?: string
    iconName?: IconName
    badge?: string
    emptyTitle?: string
    actionLabel?: string
    targetId?: string
    page?: string
  }>(),
  {
    description: '',
    iconName: 'info',
    badge: '',
    emptyTitle: '',
    actionLabel: '',
    targetId: '',
    page: 'placeholder',
  },
)
const emit = defineEmits<{ action: [] }>()

const navigation = useNavigationStore()
const highlighted = computed(
  () => props.targetId !== '' && navigation.lastHighlight === props.targetId,
)
</script>

<template>
  <section
    class="route-page"
    :class="{
      'orbit-search-highlight': highlighted,
      'orbit-search-selected': highlighted,
    }"
    :data-page="page"
    :data-search-target="targetId"
  >
    <div class="route-page__header">
      <h1 class="route-page__title">{{ title }}</h1>
      <DsBadge v-if="badge" :label="badge" variant="neutral" data-placeholder-badge />
    </div>

    <!-- CUI-315 / placeholders: explicit standard empty state, never a fake page. -->
    <DsEmptyState
      :title="emptyTitle || translate('page.placeholder.title')"
      :description="description || translate('page.placeholder.description')"
      :icon="iconName ?? 'info'"
      :action-label="actionLabel ?? ''"
      @action="emit('action')"
    />
  </section>
</template>

<style scoped>
.route-page {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-4);
}

.route-page__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-3);
}

.route-page__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
  font-weight: var(--orbit-type-title-md-weight);
  line-height: var(--orbit-type-title-md-line-height);
}
</style>
