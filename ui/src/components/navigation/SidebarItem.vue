<script setup lang="ts">
import { computed } from 'vue'

import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    label: string
    path: string
    iconName: IconName
    collapsed?: boolean
    active?: boolean
    badge?: number
  }>(),
  { collapsed: false, active: false, badge: 0 },
)

const emit = defineEmits<{ select: [path: string] }>()

const badgeLabel = computed(() => (props.badge > 99 ? '99+' : String(props.badge)))
const badgeTitle = computed(() => translate('sidebar.badge', { count: props.badge }))
</script>

<template>
  <li class="sidebar-item" :data-nav-item="props.path" :data-nav-path="props.path">
    <DsTooltip v-if="props.collapsed" :label="props.label">
      <template #default="{ tooltipId }">
        <a
          class="sidebar-item__link"
          :class="{
            'sidebar-item__link--active': props.active,
            'sidebar-item__link--collapsed': props.collapsed,
          }"
          :href="props.path"
          :title="props.label"
          data-nav-focusable
          :aria-current="props.active ? 'page' : undefined"
          :aria-describedby="tooltipId"
          @click.prevent="emit('select', props.path)"
        >
          <component
            :is="icon(props.iconName)"
            :size="ICON_SIZES.md"
            class="sidebar-item__icon"
            aria-hidden="true"
          />
          <span class="sidebar-item__label">{{ props.label }}</span>
          <span
            v-if="props.badge > 0"
            class="sidebar-item__badge"
            :title="badgeTitle"
            :aria-label="badgeTitle"
          >
            {{ badgeLabel }}
          </span>
        </a>
      </template>
    </DsTooltip>
    <a
      v-else
      class="sidebar-item__link"
      :class="{
        'sidebar-item__link--active': props.active,
        'sidebar-item__link--collapsed': props.collapsed,
      }"
      :href="props.path"
      :title="props.label"
      data-nav-focusable
      :aria-current="props.active ? 'page' : undefined"
      @click.prevent="emit('select', props.path)"
    >
      <component
        :is="icon(props.iconName)"
        :size="ICON_SIZES.md"
        class="sidebar-item__icon"
        aria-hidden="true"
      />
      <span class="sidebar-item__label">{{ props.label }}</span>
      <span
        v-if="props.badge > 0"
        class="sidebar-item__badge"
        :title="badgeTitle"
        :aria-label="badgeTitle"
      >
        {{ badgeLabel }}
      </span>
    </a>
  </li>
</template>

<style scoped>
.sidebar-item {
  list-style: none;
  margin: 0;
  padding: 0 var(--orbit-space-2);
}

.sidebar-item + .sidebar-item {
  margin-top: var(--orbit-space-half);
}

.sidebar-item__link {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-row-default);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  text-decoration: none;
  border-radius: var(--orbit-radius-md);
}

.sidebar-item__link:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}

.sidebar-item__link--active {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-selected);
}

/* SIDEBAR-005: 56 px mode keeps the icon only, with the tooltip as label. */
.sidebar-item__link--collapsed {
  justify-content: center;
  padding-inline: 0;
}

.sidebar-item__link--collapsed .sidebar-item__label,
.sidebar-item__link--collapsed .sidebar-item__badge {
  display: none;
}

.sidebar-item__link--active::before {
  position: absolute;
  top: var(--orbit-space-1half);
  bottom: var(--orbit-space-1half);
  left: 0;
  width: var(--orbit-border-width-thick);
  content: '';
  background-color: var(--orbit-color-action-primary-bg);
  border-radius: var(--orbit-radius-full);
}

.sidebar-item__icon {
  flex: none;
  color: var(--orbit-color-text-muted);
}

.sidebar-item__link:hover .sidebar-item__icon,
.sidebar-item__link--active .sidebar-item__icon {
  color: var(--orbit-color-text-primary);
}

.sidebar-item__label {
  overflow: hidden;
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sidebar-item__badge {
  min-width: var(--orbit-space-4);
  margin-left: auto;
  padding-inline: var(--orbit-space-1half);
  font-size: var(--orbit-type-micro-size);
  font-weight: var(--orbit-type-micro-weight);
  line-height: var(--orbit-type-micro-line-height);
  color: var(--orbit-color-text-secondary);
  text-align: center;
  background-color: var(--orbit-color-surface-hover);
  border-radius: var(--orbit-radius-full);
}
</style>
