<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { LocalPreferenceStore } from '@/services/preferences'
import type { ViewTabItem } from '@/types/navigation'

const props = withDefaults(
  defineProps<{
    items: readonly ViewTabItem[]
    active: string
    /** LAYOUT-014/UX-004: active sub-view restored when coming back. */
    storageKey?: string
    compact?: boolean
    label?: string
    panelId?: string
  }>(),
  { storageKey: '', compact: false, label: '', panelId: 'view-panel' },
)
const emit = defineEmits<{ select: [id: string] }>()

const preferences = new LocalPreferenceStore()
const selected = ref(props.active)

const vertical = computed(() => !props.compact && props.items.length >= 3)
const label = computed(() => props.label || translate('secondaryNav.label'))

function persistKey(): string {
  return props.storageKey ? `view.${props.storageKey}.tab` : ''
}

function select(id: string): void {
  if (!props.items.some((item) => item.id === id)) return
  selected.value = id
  if (props.storageKey) preferences.write(persistKey(), id)
  emit('select', id)
}

watch(
  () => props.active,
  (next) => {
    selected.value = next
  },
)

onMounted(() => {
  if (!props.storageKey) return
  const stored = preferences.read<string>(persistKey(), '')
  if (stored && stored !== props.active && props.items.some((item) => item.id === stored)) {
    select(stored)
  }
})

function onVerticalKeydown(event: KeyboardEvent): void {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
  const index = props.items.findIndex((item) => item.id === selected.value)
  let next = index
  if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = props.items.length - 1
  else if (event.key === 'ArrowDown') next = (index + 1 + props.items.length) % props.items.length
  else next = index <= 0 ? props.items.length - 1 : index - 1
  const item = props.items[next]
  if (item) {
    event.preventDefault()
    select(item.id)
  }
}

function onTabsKeydown(event: KeyboardEvent): void {
  if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)) return
  const index = props.items.findIndex((item) => item.id === selected.value)
  let next = index
  if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = props.items.length - 1
  else if (event.key === 'ArrowRight') next = (index + 1 + props.items.length) % props.items.length
  else next = index <= 0 ? props.items.length - 1 : index - 1
  const item = props.items[next]
  if (item) {
    event.preventDefault()
    select(item.id)
    document.getElementById(`tab-${item.id}`)?.focus()
  }
}
</script>

<template>
  <!-- CUI-306: secondary nav for ≥ 3 sub-views, tabs otherwise / in compact. -->
  <nav v-if="vertical" class="secondary-nav" :aria-label="label">
    <ul class="secondary-nav__list">
      <li v-for="item in props.items" :key="item.id">
        <button
          class="secondary-nav__item"
          :class="{ 'secondary-nav__item--selected': selected === item.id }"
          type="button"
          :aria-current="selected === item.id ? 'page' : undefined"
          :data-tab-id="item.id"
          @click="select(item.id)"
          @keydown="onVerticalKeydown"
        >
          <span class="secondary-nav__label">{{ item.label }}</span>
          <span v-if="item.badge" class="secondary-nav__badge">{{ item.badge }}</span>
          <component
            :is="icon('error')"
            v-if="item.error"
            :size="ICON_SIZES.sm"
            class="secondary-nav__error"
            aria-hidden="true"
          />
        </button>
      </li>
    </ul>
  </nav>

  <div v-else class="view-tabs" role="tablist" :aria-label="label" @keydown="onTabsKeydown">
    <button
      v-for="item in props.items"
      :id="`tab-${item.id}`"
      :key="item.id"
      class="view-tabs__tab"
      :class="{ 'view-tabs__tab--selected': selected === item.id }"
      type="button"
      role="tab"
      :aria-selected="selected === item.id"
      :aria-controls="props.panelId"
      :tabindex="selected === item.id ? 0 : -1"
      :data-tab-id="item.id"
      @click="select(item.id)"
    >
      <span>{{ item.label }}</span>
      <span v-if="item.badge" class="view-tabs__badge">{{ item.badge }}</span>
      <component
        :is="icon('error')"
        v-if="item.error"
        :size="ICON_SIZES.sm"
        class="view-tabs__error"
        aria-hidden="true"
      />
    </button>
  </div>
</template>

<style scoped>
.secondary-nav {
  width: var(--orbit-layout-secondary-nav-width);
  min-width: var(--orbit-layout-secondary-nav-width);
  padding: var(--orbit-space-2);
  border-right: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.secondary-nav__list {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-half);
  margin: 0;
  padding: 0;
  list-style: none;
}

.secondary-nav__item {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  width: 100%;
  min-height: var(--orbit-layout-control-md);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  text-align: left;
  background: transparent;
  border: none;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.secondary-nav__item:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}

.secondary-nav__item--selected {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-selected);
}

.secondary-nav__item--selected::before {
  position: absolute;
  top: var(--orbit-space-1half);
  bottom: var(--orbit-space-1half);
  left: 0;
  width: var(--orbit-border-width-thick);
  content: '';
  background-color: var(--orbit-color-action-primary-bg);
}

.secondary-nav__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.secondary-nav__badge,
.view-tabs__badge {
  margin-left: auto;
  padding-inline: var(--orbit-space-1half);
  font-size: var(--orbit-type-micro-size);
  background-color: var(--orbit-color-surface-hover);
  border-radius: var(--orbit-radius-full);
}

.secondary-nav__error,
.view-tabs__error {
  color: var(--orbit-color-feedback-error-fg);
}

.view-tabs {
  display: flex;
  gap: 0;
  overflow-x: auto;
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.view-tabs__tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-row-default);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  white-space: nowrap;
  background: transparent;
  border: none;
  cursor: pointer;
}

.view-tabs__tab:hover {
  color: var(--orbit-color-text-primary);
}

.view-tabs__tab--selected {
  color: var(--orbit-color-text-primary);
  font-weight: 500;
}

.view-tabs__tab--selected::after {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: var(--orbit-border-width-thick);
  content: '';
  background-color: var(--orbit-color-action-primary-bg);
}
</style>
