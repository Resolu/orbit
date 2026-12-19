<script setup lang="ts">
/**
 * Generated configuration form of one plugin (prompt 15-10).
 *
 * The JSON Schema declared by the manifest drives the controls (text,
 * textarea, select, toggle, number); the Core is the only writer. Secrets are
 * never pre-filled: a masked value shows an empty password field meaning
 * "leave empty to keep". A stale revision (409 conflict) is surfaced with an
 * explicit reload-and-reapply choice instead of silently overwriting.
 */
import { computed, onMounted, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import DsTextarea from '@/components/ds/forms/DsTextarea.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { CoreApiError } from '@/services/core-api'
import type { PluginConfigSnapshot } from '@/types/core-api'

interface ConfigField {
  path: string
  label: string
  description: string
  type: 'string' | 'textarea' | 'password' | 'number' | 'integer' | 'boolean' | 'select'
  options: SelectOption[]
  secret: boolean
  hasValue: boolean
}

const props = defineProps<{
  pluginId: string
  getConfig: (pluginId: string) => Promise<PluginConfigSnapshot>
  saveConfig: (
    pluginId: string,
    patch: Record<string, unknown>,
    ifRevision: string,
  ) => Promise<{ saved: boolean; revision: string; config: Record<string, unknown> }>
}>()

const emit = defineEmits<{ saved: [revision: string] }>()

const SECRET_KEY = /(password|secret|token|api_key|private_key)/i

/** JSON deep copy: configuration values are plain JSON, never class instances. */
function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}
const MAX_FIELDS = 200
const MAX_DEPTH = 4

const loading = ref(true)
const loadError = ref(false)
const snapshot = ref<PluginConfigSnapshot | null>(null)
const draft = ref<Record<string, unknown>>({})
const initial = ref<Record<string, unknown>>({})
const fieldErrors = ref<Record<string, string>>({})
const generalError = ref('')
const conflict = ref(false)
const saving = ref(false)
const savedMessage = ref('')
const confirmOpen = ref(false)

function isSecret(path: string, node: Record<string, unknown>): boolean {
  const last = path.split('.').pop() ?? path
  return (
    SECRET_KEY.test(last) || node['writeOnly'] === true || node['format'] === 'password'
  )
}

function valueAt(source: Record<string, unknown>, path: string): unknown {
  let node: unknown = source
  for (const segment of path.split('.')) {
    if (node === null || typeof node !== 'object' || Array.isArray(node)) return undefined
    node = (node as Record<string, unknown>)[segment]
  }
  return node
}

function setAt(target: Record<string, unknown>, path: string, value: unknown): void {
  const segments = path.split('.')
  let node = target
  for (const segment of segments.slice(0, -1)) {
    const child = node[segment]
    if (child === null || typeof child !== 'object' || Array.isArray(child)) {
      node[segment] = {}
    }
    node = node[segment] as Record<string, unknown>
  }
  node[segments[segments.length - 1] as string] = value
}

const fields = computed<ConfigField[]>(() => {
  const schema = snapshot.value?.schema ?? null
  if (schema === null) return []
  const properties = schema['properties']
  if (properties === null || typeof properties !== 'object') return []
  const collected: ConfigField[] = []

  function walk(node: Record<string, unknown>, prefix: string, depth: number): void {
    if (depth > MAX_DEPTH || collected.length >= MAX_FIELDS) return
    const props = node['properties']
    if (props === null || typeof props !== 'object') return
    for (const [key, raw] of Object.entries(props as Record<string, Record<string, unknown>>)) {
      if (collected.length >= MAX_FIELDS) return
      const path = prefix === '' ? key : `${prefix}.${key}`
      const child = raw ?? {}
      const type = child['type']
      if (type === 'object' && typeof child['properties'] === 'object') {
        walk(child, path, depth + 1)
        continue
      }
      const enumValues = Array.isArray(child['enum']) ? child['enum'] : null
      const secret = isSecret(path, child)
      const value = valueAt(snapshot.value?.config ?? {}, path)
      let control: ConfigField['type']
      if (enumValues !== null) control = 'select'
      else if (type === 'boolean') control = 'boolean'
      else if (type === 'integer') control = 'integer'
      else if (type === 'number') control = 'number'
      else if (secret) control = 'password'
      else if (typeof child['maxLength'] === 'number' && child['maxLength'] > 200) control = 'textarea'
      else control = 'string'
      collected.push({
        path,
        label: typeof child['title'] === 'string' ? child['title'] : key,
        description: typeof child['description'] === 'string' ? child['description'] : '',
        type: control,
        options: (enumValues ?? []).map((entry) => ({
          value: String(entry),
          label: String(entry),
        })),
        secret,
        hasValue: value !== undefined && value !== null,
      })
    }
  }

  walk(schema, '', 0)
  return collected
})

function draftValue(field: ConfigField): unknown {
  const value = valueAt(draft.value, field.path)
  if (field.secret && value === '***') return ''
  return value
}

function updateField(field: ConfigField, value: unknown): void {
  setAt(draft.value, field.path, value)
  if (fieldErrors.value[field.path] !== undefined) {
    const next = { ...fieldErrors.value }
    delete next[field.path]
    fieldErrors.value = next
  }
}

function isDirty(field: ConfigField): boolean {
  const current = valueAt(draft.value, field.path)
  const before = valueAt(initial.value, field.path)
  if (field.secret && current === '') return false
  return JSON.stringify(current) !== JSON.stringify(before)
}

const dirtyFields = computed(() => fields.value.filter((field) => isDirty(field)))
const hasDirtySecret = computed(() => dirtyFields.value.some((field) => field.secret))

function load(): void {
  loading.value = true
  loadError.value = false
  conflict.value = false
  generalError.value = ''
  savedMessage.value = ''
  props
    .getConfig(props.pluginId)
    .then((next) => {
      snapshot.value = next
      draft.value = clone(next.config)
      initial.value = clone(next.config)
    })
    .catch(() => {
      loadError.value = true
    })
    .finally(() => {
      loading.value = false
    })
}

function reset(): void {
  draft.value = clone(initial.value)
  fieldErrors.value = {}
  generalError.value = ''
}

function buildPatch(): Record<string, unknown> {
  const patch: Record<string, unknown> = {}
  for (const field of dirtyFields.value) {
    const raw = valueAt(draft.value, field.path)
    let value: unknown = raw
    if (field.type === 'number' || field.type === 'integer') {
      value = raw === '' || raw === null ? undefined : Number(raw)
    }
    if (value === undefined || (field.secret && value === '')) continue
    setAt(patch, field.path, value)
  }
  return patch
}

function requestSave(): void {
  if (dirtyFields.value.length === 0) return
  if (hasDirtySecret.value) {
    confirmOpen.value = true
    return
  }
  void save()
}

async function save(): Promise<void> {
  if (snapshot.value === null) return
  confirmOpen.value = false
  saving.value = true
  generalError.value = ''
  savedMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = await props.saveConfig(props.pluginId, buildPatch(), snapshot.value.revision)
    snapshot.value = { ...snapshot.value, config: result.config, revision: result.revision }
    draft.value = clone(result.config)
    initial.value = clone(result.config)
    savedMessage.value = translate('plugins.config.saved')
    emit('saved', result.revision)
  } catch (error) {
    if (error instanceof CoreApiError) {
      const details = error.details ?? {}
      if (error.code === 'VALIDATION_FAILED' && details['reason'] === 'conflict') {
        conflict.value = true
      } else {
        const violations = details['violations']
        if (Array.isArray(violations)) {
          const next: Record<string, string> = {}
          for (const violation of violations) {
            if (violation === null || typeof violation !== 'object') continue
            const entry = violation as Record<string, unknown>
            const path = typeof entry['path'] === 'string' ? entry['path'] : ''
            const message = typeof entry['message'] === 'string' ? entry['message'] : ''
            if (path !== '') next[path] = message
          }
          fieldErrors.value = next
        }
        generalError.value = error.message
      }
    } else {
      generalError.value = translate('plugins.config.saveFailed')
    }
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="plugin-config" data-plugin-config>
    <p v-if="loading" class="plugin-config__hint">
      {{ translate('plugins.config.loading') }}
    </p>

    <DsAlert
      v-else-if="loadError"
      level="error"
      :title="translate('plugins.config.loadFailedTitle')"
    >
      {{ translate('plugins.config.loadFailed') }}
      <DsButton variant="secondary" size="sm" @click="load">
        {{ translate('plugins.config.retry') }}
      </DsButton>
    </DsAlert>

    <DsEmptyState
      v-else-if="snapshot !== null && snapshot.schema === null"
      :title="translate('plugins.detail.tab.configuration')"
      :description="translate('plugins.detail.configuration.empty')"
      icon="settings"
    />

    <template v-else-if="snapshot !== null">
      <DsAlert v-if="conflict" level="warning" data-config-conflict>
        {{ translate('plugins.config.conflict') }}
        <div class="plugin-config__actions">
          <DsButton variant="secondary" size="sm" @click="load">
            {{ translate('plugins.config.reload') }}
          </DsButton>
        </div>
      </DsAlert>

      <DsAlert v-if="generalError !== ''" level="error" data-config-error>
        {{ generalError }}
      </DsAlert>
      <DsAlert v-if="savedMessage !== ''" level="success" data-config-saved>
        {{ savedMessage }}
      </DsAlert>

      <p v-if="fields.length === 0" class="plugin-config__hint">
        {{ translate('plugins.config.noFields') }}
      </p>

      <div v-for="field in fields" :key="field.path" class="plugin-config__field" :data-field="field.path">
        <DsToggle
          v-if="field.type === 'boolean'"
          :label="field.label"
          :description="field.description"
          :error="fieldErrors[field.path] ?? ''"
          :model-value="draftValue(field) === true"
          @update:model-value="(value: boolean) => updateField(field, value)"
        />
        <DsSelect
          v-else-if="field.type === 'select'"
          :label="field.label"
          :description="field.description"
          :options="field.options"
          :error="fieldErrors[field.path] ?? ''"
          :model-value="draftValue(field) === undefined ? null : String(draftValue(field))"
          @update:model-value="(value: string | null) => updateField(field, value)"
        />
        <DsTextarea
          v-else-if="field.type === 'textarea'"
          :label="field.label"
          :description="field.description"
          :error="fieldErrors[field.path] ?? ''"
          :model-value="String(draftValue(field) ?? '')"
          @update:model-value="(value: string) => updateField(field, value)"
        />
        <DsTextInput
          v-else
          :label="field.label"
          :description="field.description"
          :error="fieldErrors[field.path] ?? ''"
          :type="
            field.type === 'password'
              ? 'password'
              : field.type === 'number' || field.type === 'integer'
                ? 'number'
                : 'text'
          "
          :placeholder="field.secret && field.hasValue ? translate('plugins.config.secretKeep') : ''"
          :model-value="String(draftValue(field) ?? '')"
          @update:model-value="(value: string) => updateField(field, value)"
        />
      </div>

      <div class="plugin-config__actions">
        <DsButton
          variant="primary"
          :disabled="dirtyFields.length === 0 || saving"
          :loading="saving"
          data-config-save
          @click="requestSave"
        >
          {{ translate('plugins.config.save') }}
        </DsButton>
        <DsButton
          variant="secondary"
          :disabled="dirtyFields.length === 0 || saving"
          data-config-reset
          @click="reset"
        >
          {{ translate('plugins.config.reset') }}
        </DsButton>
      </div>
    </template>

    <DsConfirmationDialog
      :open="confirmOpen"
      :title="translate('plugins.config.confirmTitle')"
      :description="translate('plugins.config.confirmDescription')"
      :confirm-label="translate('plugins.config.save')"
      :danger="true"
      @confirm="save"
      @cancel="confirmOpen = false"
    />
  </div>
</template>

<style scoped>
.plugin-config {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.plugin-config__field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}
.plugin-config__actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
  align-items: center;
}
.plugin-config__hint {
  color: var(--color-text-secondary);
}
</style>
