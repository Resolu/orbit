<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { highlightTarget } from '@/services/highlight'
import { buildSearchIndex, flattenResults, searchGroups } from '@/services/search'
import { formatShortcut } from '@/services/shortcuts'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { PaletteMode, SearchItem } from '@/types/navigation'

const props = withDefaults(defineProps<{ open: boolean; mode?: PaletteMode }>(), {
  mode: 'all',
})
const emit = defineEmits<{ 'update:open': [value: boolean] }>()

const navigation = useNavigationStore()
const router = useRouterStore()

const query = ref('')
const selectedIndex = ref(0)
const root = ref<HTMLElement | null>(null)
const input = ref<HTMLInputElement | null>(null)
let returnFocus: HTMLElement | null = null

const COMMAND_ROUTES: Readonly<Record<string, string>> = {
  'install-plugin': '/plugins',
  'toggle-plugin': '/plugins',
  'grant-permission': '/permissions',
  'mark-notifications-read': '/notifications',
  'export-logs': '/logs',
}

const groups = computed(() =>
  searchGroups(
    buildSearchIndex({
      pluginGroups: navigation.pluginGroups,
      ecosystemItems: navigation.ecosystemItems,
      isVisible: navigation.isVisible,
    }),
    query.value,
    props.mode,
  ),
)
const results = computed(() => flattenResults(groups.value))
const activeItem = computed<SearchItem | undefined>(() => results.value[selectedIndex.value])
const title = computed(() =>
  props.mode === 'views' ? translate('palette.viewsTitle') : translate('palette.title'),
)
const placeholder = computed(() =>
  props.mode === 'views' ? translate('palette.viewsPlaceholder') : translate('palette.placeholder'),
)

watch(
  () => results.value.length,
  (length) => {
    if (length === 0) selectedIndex.value = 0
    else if (selectedIndex.value >= length) selectedIndex.value = length - 1
  },
)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    void nextTick(() => input.value?.focus())
  },
)

function close(): void {
  emit('update:open', false)
  void nextTick(() => returnFocus?.focus())
}

useEscapeLayer(
  computed(() => props.open),
  () => close(),
)

function optionId(id: string): string {
  return `palette-option-${id.replace(/[^a-zA-Z0-9_-]/g, '-')}`
}

function itemShortcut(item: SearchItem): string | null {
  return item.shortcut ? formatShortcut(item.shortcut) : null
}

function move(delta: number): void {
  const length = results.value.length
  if (length === 0) return
  selectedIndex.value = (selectedIndex.value + delta + length) % length
}

function activate(item: SearchItem | undefined): void {
  if (!item || item.disabled) return
  const commandPath = item.commandId ? COMMAND_ROUTES[item.commandId] : undefined
  const target = commandPath ?? item.path
  if (target === undefined) return
  router.navigate(target)
  navigation.setLastHighlight(item.targetId)
  close()
  void nextTick(() => {
    highlightTarget(item.targetId)
  })
}

function activatePlugin(item: SearchItem): void {
  if (item.pluginId) {
    navigation.setPluginState(item.pluginId, 'active')
  }
  const path = item.path
  if (path) {
    router.navigate(path)
    close()
    void nextTick(() => {
      highlightTarget(item.targetId)
    })
  }
}

function onInput(event: Event): void {
  query.value = (event.target as HTMLInputElement).value
  selectedIndex.value = 0
}

function focusables(): HTMLElement[] {
  const node = root.value
  if (!node) return []
  return Array.from(
    node.querySelectorAll<HTMLElement>('input, button, [href], [tabindex]:not([tabindex="-1"])'),
  ).filter((element) => element.closest('[style*="display: none"]') === null)
}

function onPaletteKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    move(1)
    return
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault()
    move(-1)
    return
  }
  if (event.key === 'Enter') {
    event.preventDefault()
    activate(activeItem.value)
    return
  }
  if (event.key === 'Home' && results.value.length > 0) {
    event.preventDefault()
    selectedIndex.value = 0
    return
  }
  if (event.key === 'End' && results.value.length > 0) {
    event.preventDefault()
    selectedIndex.value = results.value.length - 1
    return
  }
  if (event.key === 'Tab') {
    const elements = focusables()
    if (elements.length === 0) return
    const index = elements.indexOf(document.activeElement as HTMLElement)
    const next = event.shiftKey
      ? index <= 0
        ? elements.length - 1
        : index - 1
      : index < 0 || index >= elements.length - 1
        ? 0
        : index + 1
    event.preventDefault()
    elements[next]?.focus()
  }
}
</script>

<template>
  <!-- SEARCH-001: level 4 overlay, 640 px, anchored at 20 % of the viewport. -->
  <div v-if="props.open" class="command-palette" data-testid="command-palette" @click.self="close">
    <section
      ref="root"
      class="command-palette__surface"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
      @keydown="onPaletteKeydown"
    >
      <header class="command-palette__header">
        <component :is="icon('search')" :size="ICON_SIZES.md" aria-hidden="true" />
        <input
          ref="input"
          class="command-palette__input"
          role="combobox"
          type="text"
          autocomplete="off"
          spellcheck="false"
          aria-autocomplete="list"
          aria-controls="palette-results"
          :aria-expanded="props.open"
          :aria-activedescendant="activeItem ? optionId(activeItem.id) : undefined"
          :aria-label="title"
          :placeholder="placeholder"
          :value="query"
          @input="onInput"
        />
        <button
          class="command-palette__close"
          type="button"
          :aria-label="translate('palette.close')"
          :title="translate('palette.close')"
          @click="close"
        >
          <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </button>
      </header>

      <div id="palette-results" class="command-palette__results" role="listbox" :aria-label="title">
        <template v-if="results.length > 0">
          <section
            v-for="group in groups"
            :key="group.id"
            class="palette-group"
            role="group"
            :aria-label="translate(group.labelKey)"
            :data-palette-group="group.id"
          >
            <h2 class="palette-group__title">{{ translate(group.labelKey) }}</h2>
            <div
              v-for="item in group.items"
              :id="optionId(item.id)"
              :key="item.id"
              class="palette-item"
              :class="{
                'palette-item--selected': activeItem?.id === item.id,
                'palette-item--disabled': item.disabled,
              }"
              role="option"
              :aria-selected="activeItem?.id === item.id"
              :aria-disabled="item.disabled ? 'true' : undefined"
              :title="item.disabled ? item.disabledReason : undefined"
              :data-search-item="item.id"
              @mouseenter="selectedIndex = results.indexOf(item)"
              @click="activate(item)"
            >
              <component :is="icon(item.icon)" :size="ICON_SIZES.md" aria-hidden="true" />
              <span class="palette-item__text">
                <span class="palette-item__label">{{ item.label }}</span>
                <span class="palette-item__path">{{ item.subtitle || item.pathLabel }}</span>
              </span>
              <span v-if="itemShortcut(item)" class="palette-item__shortcut">
                {{ itemShortcut(item) }}
              </span>
              <button
                v-if="item.disabled && item.replacementAction === 'activate-plugin'"
                class="palette-item__action"
                type="button"
                data-action="activate-plugin"
                @click.stop="activatePlugin(item)"
              >
                {{ translate('palette.activatePlugin') }}
              </button>
            </div>
          </section>
        </template>

        <DsEmptyState
          v-else
          class="command-palette__empty"
          :title="translate('palette.empty.title')"
          :description="translate('palette.empty.description')"
          icon="search"
        />
      </div>

      <div
        v-if="activeItem"
        class="command-palette__details"
        role="region"
        tabindex="0"
        aria-live="polite"
      >
        <strong>{{ activeItem.label }}</strong>
        <span>{{ activeItem.subtitle || activeItem.pathLabel }}</span>
        <span v-if="activeItem.disabledReason">{{ activeItem.disabledReason }}</span>
      </div>

      <p class="command-palette__count" aria-live="polite">
        {{ translate('palette.results', { count: results.length }) }}
      </p>
    </section>
  </div>
</template>

<style scoped>
.command-palette {
  position: fixed;
  inset: 0;
  z-index: var(--orbit-z-overlay);
  display: flex;
  justify-content: center;
  padding-top: 20vh;
  background-color: color-mix(in srgb, var(--orbit-color-background-primary) 60%, transparent);
}

.command-palette__surface {
  display: flex;
  flex-direction: column;
  width: 640px;
  max-width: calc(100vw - 2 * var(--orbit-space-6));
  max-height: 60vh;
  overflow: hidden;
  background-color: var(--orbit-color-surface-secondary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-xl);
  box-shadow: var(--orbit-shadow-lg);
}

.command-palette__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3) var(--orbit-space-4);
  color: var(--orbit-color-text-muted);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.command-palette__input {
  flex: 1;
  min-width: 0;
  height: var(--orbit-layout-control-md);
  color: var(--orbit-color-text-primary);
  background: transparent;
  border: none;
  outline: none;
}

.command-palette__close {
  display: grid;
  place-items: center;
  width: var(--orbit-layout-control-sm);
  height: var(--orbit-layout-control-sm);
  color: var(--orbit-color-text-secondary);
  background: transparent;
  border: none;
  border-radius: var(--orbit-radius-sm);
  cursor: pointer;
}

.command-palette__results {
  flex: 1;
  min-height: 0;
  padding: var(--orbit-space-2);
  overflow-y: auto;
}

.palette-group + .palette-group {
  margin-top: var(--orbit-space-2);
}

.palette-group__title {
  margin: var(--orbit-space-1) var(--orbit-space-2);
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  line-height: var(--orbit-type-label-line-height);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.palette-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-height: var(--orbit-layout-row-default);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.palette-item:hover,
.palette-item--selected {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-selected);
}

.palette-item--selected::before {
  position: absolute;
  top: var(--orbit-space-1half);
  bottom: var(--orbit-space-1half);
  left: 0;
  width: var(--orbit-border-width-thick);
  content: '';
  background-color: var(--orbit-color-action-primary-bg);
}

.palette-item--disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.palette-item__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.palette-item__label {
  overflow: hidden;
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.palette-item__path {
  overflow: hidden;
  font-size: var(--orbit-type-caption-size);
  line-height: var(--orbit-type-caption-line-height);
  color: var(--orbit-color-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.palette-item__shortcut {
  margin-left: auto;
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}

.palette-item__action {
  margin-left: var(--orbit-space-2);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-link);
  background: transparent;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-sm);
  cursor: pointer;
}

.command-palette__details {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  padding: var(--orbit-space-2) var(--orbit-space-4);
  font-size: var(--orbit-type-caption-size);
  line-height: var(--orbit-type-caption-line-height);
  color: var(--orbit-color-text-muted);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.command-palette__count {
  margin: 0;
  padding: var(--orbit-space-1) var(--orbit-space-4);
  font-size: var(--orbit-type-micro-size);
  color: var(--orbit-color-text-muted);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.command-palette__empty {
  margin: var(--orbit-space-4);
}
</style>
