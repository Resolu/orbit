<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import type { BreadcrumbItem } from '@/types/navigation'

const props = withDefaults(defineProps<{ items: readonly BreadcrumbItem[] }>(), { items: () => [] })
const emit = defineEmits<{ navigate: [path: string] }>()

const collapsed = computed(() => props.items.length > 4)
const head = computed(() => (collapsed.value ? props.items.slice(0, 1) : props.items.slice(0, -1)))
const middle = computed(() => (collapsed.value ? props.items.slice(1, -1) : []))
const current = computed(() => props.items.at(-1))

function open(path: string): void {
  emit('navigate', path)
}
</script>

<template>
  <!-- CRUMB-001..003: current level is never a link, >4 levels fold the middle. -->
  <nav class="breadcrumbs" :aria-label="translate('breadcrumb.label')">
    <ol class="breadcrumbs__list">
      <li v-for="item in head" :key="`head-${item.label}`" class="breadcrumbs__item">
        <a v-if="item.to" class="breadcrumbs__link" :href="item.to" @click.prevent="open(item.to)">
          {{ item.label }}
        </a>
        <span v-else class="breadcrumbs__text">{{ item.label }}</span>
        <span class="breadcrumbs__separator" aria-hidden="true">/</span>
      </li>

      <li v-if="collapsed" class="breadcrumbs__item breadcrumbs__item--overflow">
        <details class="breadcrumbs__more">
          <summary class="breadcrumbs__more-trigger" :aria-label="translate('breadcrumb.more')">
            …
          </summary>
          <ul class="breadcrumbs__more-list">
            <li v-for="item in middle" :key="`middle-${item.label}`">
              <a
                v-if="item.to"
                class="breadcrumbs__link"
                :href="item.to"
                @click.prevent="open(item.to)"
              >
                {{ item.label }}
              </a>
              <span v-else class="breadcrumbs__text">{{ item.label }}</span>
            </li>
          </ul>
        </details>
        <span class="breadcrumbs__separator" aria-hidden="true">/</span>
      </li>

      <li v-if="current" class="breadcrumbs__item">
        <span class="breadcrumbs__current" aria-current="page">{{ current.label }}</span>
      </li>
    </ol>
  </nav>
</template>

<style scoped>
.breadcrumbs {
  min-width: 0;
}

.breadcrumbs__list {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-width: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.breadcrumbs__item {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-width: 0;
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}

.breadcrumbs__link {
  overflow: hidden;
  color: var(--orbit-color-text-link);
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.breadcrumbs__link:hover {
  text-decoration: underline;
}

.breadcrumbs__current,
.breadcrumbs__text {
  overflow: hidden;
  color: var(--orbit-color-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.breadcrumbs__separator {
  color: var(--orbit-color-text-muted);
}

.breadcrumbs__more {
  position: relative;
}

.breadcrumbs__more-trigger {
  color: var(--orbit-color-text-muted);
  cursor: pointer;
  list-style: none;
}

.breadcrumbs__more-trigger::-webkit-details-marker {
  display: none;
}

.breadcrumbs__more-list {
  position: absolute;
  top: calc(100% + var(--orbit-space-2));
  left: 0;
  z-index: var(--orbit-z-dropdown);
  display: grid;
  gap: var(--orbit-space-1);
  min-width: 180px;
  max-width: 320px;
  margin: 0;
  padding: var(--orbit-space-2);
  list-style: none;
  background-color: var(--orbit-color-surface-secondary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-md);
  box-shadow: var(--orbit-shadow-sm);
}
</style>
