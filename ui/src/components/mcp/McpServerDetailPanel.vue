<script setup lang="ts">
/**
 * Side panel of one consumed external MCP server (prompt 08-03, ui 10 §4).
 *
 * Consumer, declared transport/command, Connection Status + uptime, the
 * consumption permission, the untrusted-third-party warning
 * (MCP-CONS-004/SEC-006), the declared tools and the latest errors
 * (ERR-002/003) with the two confirmed actions. Environment variables are
 * shown by **name and update date only** (CUI-1003): no value ever reaches
 * this component.
 */
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import { useViewport } from '@/composables/useViewport'
import { translate } from '@/i18n'
import { errorsOfServer, uptimeLabel } from '@/services/mcp'
import { formatRelativeTime } from '@/utils/time'
import type { McpError, McpServer } from '@/types/mcp'

defineProps<{ open: boolean; server: McpServer | null; errors: McpError[] }>()
const emit = defineEmits<{
  close: []
  navigate: [path: string]
  stop: [server: McpServer]
  reconnect: [server: McpServer]
}>()

// NAV-001: on compact the detail becomes an overlay over the tab content.
const viewport = useViewport()

function logsPath(server: McpServer): string {
  return `/logs?q=${encodeURIComponent(server.plugin_id)}`
}
</script>

<template>
  <DsSidePanel
    :open="open"
    :title="server ? translate('mcp.servers.detail.title', { name: server.server }) : translate('mcp.servers.label')"
    :overlay="viewport.regime.value === 'compact'"
    @close="emit('close')"
  >
    <div v-if="server" class="mcp-detail">
      <section class="mcp-detail__section">
        <span class="mcp-detail__label">{{ translate('mcp.servers.detail.consumer') }}</span>
        <button
          type="button"
          class="mcp-link"
          @click="emit('navigate', `/plugins/${encodeURIComponent(server.plugin_id)}`)"
        >
          plugin:{{ server.plugin_id }}
        </button>
        <span class="mcp-muted">{{ translate('mcp.servers.detail.ownedSession') }}</span>
      </section>

      <section class="mcp-detail__section">
        <span class="mcp-detail__label">{{ translate('mcp.servers.detail.transport') }}</span>
        <span class="mcp-mono">{{ server.transport }}</span>
        <span v-if="server.command.length > 0" class="mcp-mono mcp-command">
          {{ server.command.join(' ') }}
        </span>
        <span class="mcp-muted">{{ translate('mcp.servers.detail.declared') }}</span>
      </section>

      <section class="mcp-detail__section">
        <span class="mcp-detail__label">{{ translate('mcp.servers.detail.state') }}</span>
        <DsConnectionStatus
          :status="server.state"
          :attempts="{ current: server.attempts, max: server.max_attempts || server.attempts }"
          :last-data-at="''"
        />
        <span v-if="server.uptime_seconds !== null" class="mcp-muted mcp-mono">
          {{ translate('mcp.servers.detail.uptime', { uptime: uptimeLabel(server.uptime_seconds) }) }}
        </span>
        <span v-if="server.last_error" class="mcp-muted mcp-mono">{{ server.last_error }}</span>
      </section>

      <section class="mcp-detail__section">
        <span class="mcp-detail__label">{{ translate('mcp.servers.detail.permission') }}</span>
        <span v-if="server.permission" class="mcp-mono">{{ server.permission }}</span>
        <span v-else class="mcp-muted">{{ translate('mcp.servers.detail.noPermission') }}</span>
        <button type="button" class="mcp-link" @click="emit('navigate', '/permissions')">
          {{ translate('mcp.openPermissions') }}
        </button>
      </section>

      <DsAlert
        level="warning"
        :title="translate('mcp.servers.detail.untrusted.title')"
        :description="translate('mcp.servers.detail.untrusted.description')"
      />

      <section class="mcp-detail__section">
        <span class="mcp-detail__label">{{ translate('mcp.servers.detail.secrets') }}</span>
        <p v-if="server.env_keys.length === 0" class="mcp-muted">
          {{ translate('mcp.servers.detail.noSecrets') }}
        </p>
        <template v-else>
          <div class="mcp-detail__secrets">
            <DsBadge
              v-for="name in server.env_keys"
              :key="name"
              :label="name"
              variant="mono"
              :truncate="false"
            />
          </div>
          <span class="mcp-muted">
            {{ translate('mcp.servers.detail.secretsHint') }}
            <template v-if="server.env_updated_at">
              {{ formatRelativeTime(server.env_updated_at) }}
            </template>
          </span>
        </template>
      </section>

      <section class="mcp-detail__section">
        <details open>
          <summary class="mcp-detail__label">
            {{ translate('mcp.servers.detail.tools', { count: server.tools?.length ?? 0 }) }}
          </summary>
          <p v-if="server.tools === null" class="mcp-muted">
            {{ translate('mcp.servers.detail.toolsUnknown') }}
          </p>
          <ul v-else class="mcp-detail__list">
            <li v-for="tool in server.tools" :key="tool" class="mcp-mono">{{ tool }}</li>
          </ul>
        </details>
      </section>

      <section class="mcp-detail__section">
        <h3 class="mcp-detail__heading">
          {{ translate('mcp.servers.detail.errors', { count: errorsOfServer(errors, server).length }) }}
        </h3>
        <p v-if="errorsOfServer(errors, server).length === 0" class="mcp-muted">
          {{ translate('mcp.servers.detail.noErrors') }}
        </p>
        <ul v-else class="mcp-detail__list">
          <li v-for="error in errorsOfServer(errors, server)" :key="`${error.timestamp}-${error.orbit_code}`">
            <span class="mcp-mono">{{ error.orbit_code }}</span>
            <span class="mcp-muted">{{ error.mcp_error ?? error.result }}</span>
          </li>
        </ul>
        <button type="button" class="mcp-link" @click="emit('navigate', logsPath(server))">
          {{ translate('mcp.errors.openLogs') }}
        </button>
      </section>

      <div class="mcp-detail__actions">
        <DsButton
          variant="secondary"
          :disabled="server.retained === true || server.state === 'disconnected'"
          @click="emit('reconnect', server)"
        >
          {{ translate('mcp.servers.reconnect') }}
        </DsButton>
        <DsButton
          variant="danger"
          :disabled="server.retained === true"
          @click="emit('stop', server)"
        >
          {{ translate('mcp.servers.stop') }}
        </DsButton>
      </div>
    </div>
  </DsSidePanel>
</template>

<style scoped>
.mcp-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.mcp-detail__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.mcp-detail__label {
  color: var(--orbit-color-text-primary);
  font-weight: var(--orbit-type-weight-medium);
}

.mcp-detail__heading {
  margin: 0;
  font-size: var(--orbit-type-heading-sm-size);
}

.mcp-detail__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.mcp-detail__secrets {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-1);
}

.mcp-detail__actions {
  display: flex;
  gap: var(--orbit-space-2);
  justify-content: flex-end;
}

.mcp-command {
  overflow-wrap: anywhere;
}

.mcp-mono {
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-sm-size);
}

.mcp-link {
  background: none;
  border: 0;
  padding: 0;
  color: var(--orbit-color-accent-text);
  cursor: pointer;
  text-align: left;
}

.mcp-muted {
  color: var(--orbit-color-text-muted);
}
</style>
