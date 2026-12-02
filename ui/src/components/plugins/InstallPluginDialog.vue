<script setup lang="ts">
/**
 * Install-plugin dialog (prompt 04-06, CUI-505/506, SEC-005, INSTALL-002,
 * RT-005, DEC-V11).
 *
 * Flow: choose a `.zip` archive → « Scanning archive… » (INSTALL-002) →
 * the SEC-005 preflight report is shown **before** acceptance — packages,
 * capabilities, tools, recommended permissions (suggestions only: checking
 * them never grants anything, DEC-V11/CUI-506) and dependencies; a blocked
 * report (invalid manifest or RT-005 conflict) disables the Install button.
 * Acceptance runs the installation and reports the outcome; a failure never
 * leaves a partial installation Core-side (SEC-005 all-or-nothing).
 */
import { computed, ref, useId, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCheckbox from '@/components/ds/forms/DsCheckbox.vue'
import DsProgress from '@/components/ds/data/DsProgress.vue'
import type { FeedbackLevel } from '@/components/ds/types'
import {
  CoreApiError,
  CoreAdminApiClient,
  MAX_ARCHIVE_BYTES,
  type InstallClient,
} from '@/services/core-api'
import type { InstallPreflightReport } from '@/types/core-api'
import { translate } from '@/i18n'
import { useToastStore } from '@/stores/toasts'

const props = defineProps<{
  open: boolean
  /** Injected client (tests); production uses the 04-04 contract. */
  api?: InstallClient | undefined
}>()

const emit = defineEmits<{ close: []; installed: [] }>()

const toasts = useToastStore()
const dialogId = useId()

type Phase = 'select' | 'scanning' | 'report' | 'installing' | 'done'

const phase = ref<Phase>('select')
const fileName = ref('')
/** The selected archive is kept outside the input: the selection phase unmounts it. */
const selectedFile = ref<File | null>(null)
const report = ref<InstallPreflightReport | null>(null)
const failure = ref<string | null>(null)
const outcomeInstalled = ref(false)
/** DEC-V11: the checked suggestions are purely informational. */
const checkedPermissions = ref<string[]>([])
const fileInput = ref<HTMLInputElement | null>(null)

const client = computed<InstallClient>(
  () => props.api ?? new CoreAdminApiClient({ tokenProvider: () => null }),
)

const canInstall = computed(() => {
  const current = report.value
  return current !== null && !current.blocking
})

const alertLevel = computed<FeedbackLevel>(() => (canInstall.value ? 'info' : 'error'))

watch(
  () => props.open,
  (open) => {
    if (open) reset()
  },
)

function reset(): void {
  phase.value = 'select'
  fileName.value = ''
  selectedFile.value = null
  report.value = null
  failure.value = null
  outcomeInstalled.value = false
  checkedPermissions.value = []
  if (fileInput.value !== null) fileInput.value.value = ''
}

function close(): void {
  emit('close')
}

function chooseFile(): void {
  fileInput.value?.click()
}

async function onFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file === undefined) return
  selectedFile.value = file
  fileName.value = file.name
  if (file.size > MAX_ARCHIVE_BYTES) {
    phase.value = 'select'
    failure.value = translate('plugins.install.fileTooLarge')
    return
  }
  failure.value = null
  phase.value = 'scanning'
  try {
    report.value = await client.value.installPreflight(file)
    checkedPermissions.value = []
    phase.value = 'report'
  } catch (error) {
    phase.value = 'select'
    failure.value = errorMessage(error)
  }
}

function errorMessage(error: unknown): string {
  if (error instanceof CoreApiError) {
    return `${translate('plugins.install.failed')} ${error.message}`
  }
  return translate('plugins.install.failed')
}

function togglePermission(permission: string, checked: boolean): void {
  const next = new Set(checkedPermissions.value)
  if (checked) next.add(permission)
  else next.delete(permission)
  checkedPermissions.value = [...next].sort()
}

async function install(): Promise<void> {
  if (!canInstall.value) return
  const file = selectedFile.value
  if (file === null) return
  phase.value = 'installing'
  try {
    const outcome = await client.value.installArchive(file)
    outcomeInstalled.value = outcome.activated
    phase.value = 'done'
    emit('installed')
    toasts.show({
      level: 'success',
      title: translate('plugins.install.success', { plugin: outcome.plugin_id ?? fileName.value }),
      message: outcome.activated
        ? translate('plugins.list.installHint')
        : translate('plugins.install.successInactive', {
            plugin: outcome.plugin_id ?? fileName.value,
          }),
    })
  } catch (error) {
    phase.value = 'report'
    failure.value = errorMessage(error)
  }
}

function reportIssues(current: InstallPreflightReport): string[] {
  const issues: string[] = []
  if (!current.manifest_valid) issues.push(...current.manifest_issues)
  if (!current.dependencies_ok) issues.push(...current.dependency_conflicts)
  return issues
}
</script>

<template>
  <div v-if="props.open" class="ds-dialog-overlay">
    <div
      class="ds-dialog install-dialog"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="`${dialogId}-title`"
    >
      <div class="ds-dialog__header">
        <h2 :id="`${dialogId}-title`" class="ds-dialog__title">
          {{ translate('plugins.install.title') }}
        </h2>
        <p v-if="phase === 'select'" class="ds-dialog__description">
          {{ translate('plugins.install.selectHint') }}
        </p>
      </div>

      <!-- Phase 1: archive selection (SEC-005: zip only, 64 MiB cap). -->
      <template v-if="phase === 'select'">
        <DsAlert
          v-if="failure !== null"
          level="error"
          :title="translate('plugins.install.failed')"
          :description="failure"
        />
        <input
          ref="fileInput"
          class="install-dialog__input"
          type="file"
          accept=".zip,application/zip"
          :aria-label="translate('plugins.install.select')"
          @change="onFileChange"
        />
        <div class="ds-dialog__actions">
          <DsButton variant="secondary" @click="close">
            {{ translate('plugins.install.cancel') }}
          </DsButton>
          <DsButton variant="primary" @click="chooseFile">
            {{ translate('plugins.install.browse') }}
          </DsButton>
        </div>
      </template>

      <!-- Phase 2: scanning (INSTALL-002: the busy state is always announced). -->
      <template v-else-if="phase === 'scanning'">
        <DsProgress :value="null" :label="translate('plugins.install.scanning')" />
      </template>

      <!-- Phase 3: the SEC-005 report, shown before acceptance (CUI-505). -->
      <template v-else-if="phase === 'report' && report !== null">
        <DsAlert
          v-if="failure !== null"
          level="error"
          :title="translate('plugins.install.failed')"
          :description="failure"
        />
        <DsAlert
          :level="alertLevel"
          :title="report.blocking ? translate('plugins.install.blocked') : report.name"
          :description="
            report.blocking
              ? translate('plugins.install.blockedReason', { reason: report.blocked_reason })
              : report.description
          "
        />
        <div v-if="reportIssues(report).length > 0" class="install-dialog__issues">
          <p class="install-dialog__section-title">
            {{
              !report.manifest_valid
                ? translate('plugins.install.invalid')
                : translate('plugins.install.dependencies.conflict')
            }}
          </p>
          <ul>
            <li v-for="issue in reportIssues(report)" :key="issue">{{ issue }}</li>
          </ul>
        </div>
        <p class="ds-dialog__description">{{ translate('plugins.install.report.description') }}</p>

        <section class="install-dialog__section">
          <h3 class="install-dialog__section-title">
            {{ translate('plugins.install.packages') }}
          </h3>
          <p v-if="report.packages.length === 0" class="install-dialog__hint">
            {{ translate('plugins.install.packages.none') }}
          </p>
          <ul v-else class="install-dialog__list">
            <li v-for="pkg in report.packages" :key="pkg.name">
              <span class="install-dialog__mono">
                {{ pkg.name }}<template v-if="pkg.version"> @{{ pkg.version }}</template>
              </span>
              <span v-if="pkg.optional" class="install-dialog__hint">
                ({{ translate('plugins.install.packages.optional') }})
              </span>
            </li>
          </ul>
        </section>

        <section class="install-dialog__section">
          <h3 class="install-dialog__section-title">
            {{ translate('plugins.install.capabilities') }}
          </h3>
          <p v-if="report.capabilities.length === 0" class="install-dialog__hint">
            {{ translate('plugins.install.capabilities.none') }}
          </p>
          <ul v-else class="install-dialog__list">
            <li v-for="capability in report.capabilities" :key="capability">
              {{ capability }}
            </li>
          </ul>
          <h3 class="install-dialog__section-title">{{ translate('plugins.install.tools') }}</h3>
          <p v-if="report.tools.length === 0" class="install-dialog__hint">
            {{ translate('plugins.install.tools.none') }}
          </p>
          <ul v-else class="install-dialog__list">
            <li v-for="tool in report.tools" :key="tool">{{ tool }}</li>
          </ul>
        </section>

        <section class="install-dialog__section">
          <h3 class="install-dialog__section-title">
            {{ translate('plugins.install.permissions') }}
          </h3>
          <p class="install-dialog__hint">
            {{ translate('plugins.install.permissionsHint') }}
          </p>
          <div v-if="report.recommended_permissions.length > 0" class="install-dialog__checks">
            <DsCheckbox
              v-for="permission in report.recommended_permissions"
              :key="permission"
              :label="permission"
              :model-value="checkedPermissions.includes(permission)"
              @update:model-value="togglePermission(permission, $event)"
            />
          </div>
          <p v-else class="install-dialog__hint">
            {{ translate('plugins.install.capabilities.none') }}
          </p>
        </section>

        <section class="install-dialog__section">
          <h3 class="install-dialog__section-title">
            {{ translate('plugins.install.dependencies') }}
          </h3>
          <p class="install-dialog__hint">
            {{
              report.dependencies_ok
                ? translate('plugins.install.dependencies.ok')
                : translate('plugins.install.dependencies.conflict')
            }}
          </p>
        </section>

        <div class="ds-dialog__actions">
          <DsButton variant="secondary" @click="close">
            {{ translate('plugins.install.cancel') }}
          </DsButton>
          <DsButton variant="primary" :disabled="!canInstall" @click="install">
            {{ translate('plugins.install.confirm') }}
          </DsButton>
        </div>
      </template>

      <!-- Phase 4: installing (the Core installs all-or-nothing, SEC-005). -->
      <template v-else-if="phase === 'installing'">
        <DsProgress :value="null" :label="translate('plugins.install.installing')" />
      </template>

      <!-- Phase 5: outcome. -->
      <template v-else>
        <p class="ds-dialog__description">
          {{
            outcomeInstalled
              ? translate('plugins.list.installHint')
              : translate('plugins.install.successInactive', { plugin: report?.plugin_id ?? '' })
          }}
        </p>
        <div class="ds-dialog__actions">
          <DsButton variant="primary" @click="close">
            {{ translate('plugins.install.close') }}
          </DsButton>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.install-dialog__input {
  color: var(--orbit-color-text-primary);
  font-size: var(--orbit-type-body-md-size);
}

.install-dialog__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.install-dialog__section-title {
  margin: 0;
  font-size: var(--orbit-type-title-sm-size);
  font-weight: var(--orbit-type-title-sm-weight);
  color: var(--orbit-color-text-primary);
}

.install-dialog__list {
  margin: 0;
  padding-left: var(--orbit-space-4);
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-body-sm-size);
}

.install-dialog__hint {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.install-dialog__mono {
  font-family: var(--orbit-font-family-mono);
  font-size: var(--orbit-type-body-sm-size);
}

.install-dialog__issues ul {
  margin: var(--orbit-space-1) 0 0;
  padding-left: var(--orbit-space-4);
  color: var(--orbit-color-feedback-error-fg);
  font-size: var(--orbit-type-body-sm-size);
}

.install-dialog__checks {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
</style>
