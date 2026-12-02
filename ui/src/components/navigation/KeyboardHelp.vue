<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import type { TranslationKey } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { ACTIVE_SHORTCUTS } from '@/services/navigation-model'
import { formatShortcut } from '@/services/shortcuts'
import type { ShortcutDefinition } from '@/types/navigation'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean] }>()

const root = ref<HTMLElement | null>(null)
const closeButton = ref<HTMLButtonElement | null>(null)
let returnFocus: HTMLElement | null = null

const GROUP_ORDER: readonly ShortcutDefinition['group'][] = ['global', 'navigation', 'lists']
const GROUP_LABELS: Record<ShortcutDefinition['group'], TranslationKey> = {
  global: 'shortcut.group.global',
  navigation: 'shortcut.group.navigation',
  lists: 'shortcut.group.lists',
}

const groups = computed(() =>
  GROUP_ORDER.map((group) => ({
    id: group,
    labelKey: GROUP_LABELS[group],
    shortcuts: ACTIVE_SHORTCUTS.filter((shortcut) => shortcut.group === group),
  })).filter((group) => group.shortcuts.length > 0),
)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    void nextTick(() => closeButton.value?.focus())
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

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Tab') return
  const node = root.value
  if (!node) return
  const elements = Array.from(
    node.querySelectorAll<HTMLElement>('button, [href], [tabindex]:not([tabindex="-1"])'),
  )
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
</script>

<template>
  <!-- KEYB-003: every bound shortcut is listed, grouped by domain. -->
  <div v-if="props.open" class="keyboard-help" data-testid="keyboard-help" @click.self="close">
    <section
      ref="root"
      class="keyboard-help__surface"
      role="dialog"
      aria-modal="true"
      :aria-label="translate('help.title')"
      @keydown="onKeydown"
    >
      <header class="keyboard-help__header">
        <component :is="icon('keyboard')" :size="ICON_SIZES.md" aria-hidden="true" />
        <div class="keyboard-help__heading">
          <h2 class="keyboard-help__title">{{ translate('help.title') }}</h2>
          <p class="keyboard-help__description">{{ translate('help.description') }}</p>
        </div>
        <button
          ref="closeButton"
          class="keyboard-help__close"
          type="button"
          :aria-label="translate('help.close')"
          :title="translate('help.close')"
          @click="close"
        >
          <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </button>
      </header>

      <div class="keyboard-help__body">
        <section v-for="group in groups" :key="group.id" class="help-group">
          <h3 class="help-group__title">{{ translate(group.labelKey) }}</h3>
          <table class="help-table">
            <thead>
              <tr>
                <th scope="col">{{ translate('help.keys') }}</th>
                <th scope="col">{{ translate('help.action') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="shortcut in group.shortcuts"
                :key="shortcut.id"
                :data-shortcut-id="shortcut.id"
              >
                <td>
                  <kbd class="help-table__keys">{{ formatShortcut(shortcut.keys) }}</kbd>
                </td>
                <td>{{ translate(shortcut.labelKey) }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </section>
  </div>
</template>

<style scoped>
.keyboard-help {
  position: fixed;
  inset: 0;
  z-index: var(--orbit-z-modal);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 12vh;
  background-color: color-mix(in srgb, var(--orbit-color-background-primary) 60%, transparent);
}

.keyboard-help__surface {
  display: flex;
  flex-direction: column;
  width: 560px;
  max-width: calc(100vw - 2 * var(--orbit-space-6));
  max-height: 72vh;
  overflow: hidden;
  background-color: var(--orbit-color-surface-secondary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-xl);
  box-shadow: var(--orbit-shadow-lg);
}

.keyboard-help__header {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-4);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.keyboard-help__heading {
  flex: 1;
  min-width: 0;
}

.keyboard-help__title {
  margin: 0;
  font-size: var(--orbit-type-title-sm-size);
  font-weight: var(--orbit-type-title-sm-weight);
  line-height: var(--orbit-type-title-sm-line-height);
}

.keyboard-help__description {
  margin: var(--orbit-space-1) 0 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-muted);
}

.keyboard-help__close {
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

.keyboard-help__body {
  display: grid;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-4);
  overflow-y: auto;
}

.help-group__title {
  margin: 0 0 var(--orbit-space-2);
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  line-height: var(--orbit-type-label-line-height);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.help-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--orbit-type-body-sm-size);
}

.help-table th {
  padding: var(--orbit-space-1) var(--orbit-space-2);
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-micro-size);
  font-weight: var(--orbit-type-micro-weight);
  text-align: left;
  text-transform: uppercase;
}

.help-table td {
  padding: var(--orbit-space-1half) var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.help-table__keys {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  color: var(--orbit-color-text-primary);
  white-space: nowrap;
}
</style>
