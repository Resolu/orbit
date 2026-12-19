<script setup lang="ts">
/**
 * DsTabs (navigation.md §4, TAB-001..004).
 *
 * Complete ARIA tabs pattern: `tablist`/`tab`/`tabpanel`, roving tabindex,
 * Left/Right/Home/End move the focus and activate, `Tab` leaves the
 * tablist for the panel (A11Y-008). Only the selected panel is mounted.
 * Variants: `underline` (default) and `pills`.
 */
import { computed, nextTick, ref, useId, watch } from 'vue'

import { translate } from '@/i18n'

import type { TabItem } from '../types'

const props = withDefaults(
  defineProps<{
    items: TabItem[]
    modelValue?: string
    label?: string
    variant?: 'underline' | 'pills'
  }>(),
  { modelValue: '', label: '', variant: 'underline' },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const uid = useId()
const tabRefs = ref<HTMLButtonElement[]>([])

function firstEnabled(): string {
  return props.items.find((item) => item.disabled !== true)?.id ?? ''
}

const selected = ref<string>(props.modelValue || firstEnabled())

watch(
  () => props.modelValue,
  (value) => {
    if (value && props.items.some((item) => item.id === value && item.disabled !== true)) {
      selected.value = value
    }
  },
)

watch(
  () => props.items,
  (items) => {
    if (!items.some((item) => item.id === selected.value && item.disabled !== true)) {
      selected.value = firstEnabled()
    }
  },
)

const activeItem = computed(
  () => props.items.find((item) => item.id === selected.value) ?? props.items[0],
)
const activeId = computed(() => activeItem.value?.id ?? '')

function tabId(id: string): string {
  return `${uid}-tab-${id}`
}

function panelId(id: string): string {
  return `${uid}-panel-${id}`
}

function select(id: string): void {
  const item = props.items.find((candidate) => candidate.id === id)
  if (item === undefined || item.disabled === true) return
  selected.value = id
  emit('update:modelValue', id)
}

function enabledIndexes(): number[] {
  return props.items.reduce<number[]>((indexes, item, index) => {
    if (item.disabled !== true) indexes.push(index)
    return indexes
  }, [])
}

function moveTo(target: number): void {
  const enabled = enabledIndexes()
  const index = enabled[target]
  if (index === undefined) return
  const item = props.items[index]
  if (item === undefined) return
  select(item.id)
  void nextTick(() => tabRefs.value[index]?.focus())
}

function onKeydown(event: KeyboardEvent): void {
  const enabled = enabledIndexes()
  if (enabled.length === 0) return
  const currentIndex = props.items.findIndex((item) => item.id === activeId.value)
  const position = enabled.indexOf(currentIndex)
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowDown':
      event.preventDefault()
      moveTo((position + 1) % enabled.length)
      break
    case 'ArrowLeft':
    case 'ArrowUp':
      event.preventDefault()
      moveTo((position - 1 + enabled.length) % enabled.length)
      break
    case 'Home':
      event.preventDefault()
      moveTo(0)
      break
    case 'End':
      event.preventDefault()
      moveTo(enabled.length - 1)
      break
    default:
      break
  }
}
</script>

<template>
  <div class="ds-tabs" :class="`ds-tabs--${props.variant}`">
    <div
      class="ds-tabs__list"
      role="tablist"
      :aria-label="props.label || translate('ds.tabs.label')"
      @keydown="onKeydown"
    >
      <button
        v-for="item in props.items"
        :id="tabId(item.id)"
        :key="item.id"
        ref="tabRefs"
        type="button"
        class="ds-tabs__tab"
        role="tab"
        :aria-selected="item.id === activeId ? 'true' : 'false'"
        :aria-controls="panelId(item.id)"
        :tabindex="item.id === activeId ? 0 : -1"
        :disabled="item.disabled === true"
        @click="select(item.id)"
      >
        <span class="ds-tabs__label">{{ item.label }}</span>
        <span v-if="item.count !== undefined" class="ds-tabs__count">{{ item.count }}</span>
        <svg
          v-if="item.error === true"
          class="ds-tabs__error"
          viewBox="0 0 16 16"
          width="16"
          height="16"
          aria-hidden="true"
        >
          <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" stroke-width="1.5" />
          <path d="M8 4.5v4M8 11h.01" stroke="currentColor" stroke-width="1.5" />
        </svg>
      </button>
    </div>
    <div
      v-if="activeItem !== undefined"
      :id="panelId(activeId)"
      class="ds-tabs__panel"
      role="tabpanel"
      :aria-labelledby="tabId(activeId)"
      tabindex="0"
    >
      <slot :active="activeId" />
    </div>
  </div>
</template>

<style scoped>
.ds-tabs {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.ds-tabs__list {
  display: flex;
  gap: 0;
  overflow-x: auto;
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.ds-tabs__tab {
  position: relative;
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-row-default);
  padding: 0 var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  font-family: var(--orbit-font-sans);
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
  background: transparent;
  border: 0;
  cursor: pointer;
}

.ds-tabs__tab:hover:not(:disabled) {
  color: var(--orbit-color-text-primary);
}

.ds-tabs__tab[aria-selected='true'] {
  color: var(--orbit-color-text-primary);
  font-weight: 500;
}

.ds-tabs__tab[aria-selected='true']::after {
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: var(--orbit-border-width-thick);
  background: var(--orbit-color-action-primary-bg);
  content: '';
}

.ds-tabs--pills .ds-tabs__list {
  gap: var(--orbit-space-1);
  padding: var(--orbit-space-1);
  border-bottom: 0;
  background: var(--orbit-color-surface-primary);
  border-radius: var(--orbit-radius-md);
}

.ds-tabs--pills .ds-tabs__tab {
  height: var(--orbit-layout-control-sm);
  border-radius: var(--orbit-radius-sm);
}

.ds-tabs--pills .ds-tabs__tab[aria-selected='true'] {
  background: var(--orbit-color-surface-selected);
}

.ds-tabs--pills .ds-tabs__tab[aria-selected='true']::after {
  content: none;
}

.ds-tabs__tab:disabled {
  color: var(--orbit-color-text-disabled);
  cursor: not-allowed;
}

.ds-tabs__count {
  padding: 0 var(--orbit-space-1half);
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-micro-size);
  background: var(--orbit-color-surface-hover);
  border-radius: var(--orbit-radius-full);
}

.ds-tabs__error {
  color: var(--orbit-color-feedback-error-fg);
}

.ds-tabs__panel {
  padding-top: var(--orbit-space-4);
  outline: none;
}
</style>
