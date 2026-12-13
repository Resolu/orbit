/**
 * /capabilities page controller (prompt 04-09, ui 07).
 *
 * Read-only catalogue (discovery, never authorization). Decisions go through
 * the existing 05-04 permission endpoints; this controller only refreshes data.
 */
import { computed, ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import {
  EMPTY_CAPABILITY_FILTERS,
  countPending,
  hasActiveFilters,
  matchesCapabilityFilters,
  pendingRequestTotal,
  type CapabilityFilters,
} from '@/services/capabilities'
import type {
  AccessRequest,
  AdminCapability,
  CapabilityCatalogItem,
  CapabilityDetail,
} from '@/types/core-api'
import { translate } from '@/i18n'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import { useNavigationStore } from '@/stores/navigation'

export interface CapabilitiesApi {
  listCapabilities(filters?: {
    kind?: string
    provider?: string
    q?: string
  }): Promise<{ items: CapabilityCatalogItem[]; total: number }>
  getCapability(ref: string): Promise<CapabilityDetail>
  listAccessRequests(filters?: {
    state?: string
    consumer?: string
  }): Promise<{ items: AccessRequest[]; total: number }>
  grantAccessRequest(
    requestId: string,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<{ request: AccessRequest; grant_id: string | null }>
  rejectAccessRequest(requestId: string): Promise<{ request: AccessRequest; grant_id: string | null }>
  listPermissionCapabilities(): Promise<{ items: AdminCapability[]; total: number }>
  createGrant(input: {
    consumer: string
    capability: string
    reason?: string
    scope?: Record<string, unknown>
    dangerous_confirmed?: boolean
  }): Promise<unknown>
}

export interface UseCapabilitiesOptions {
  api?: CapabilitiesApi
}

export const CAPABILITY_PAGE_SIZES: readonly number[] = [25, 50, 100, 200]
export const CAPABILITY_DEFAULT_PAGE_SIZE = 50

export function useCapabilities(options: UseCapabilitiesOptions = {}) {
  const api: CapabilitiesApi =
    options.api ?? (new CoreAdminApiClient({ tokenProvider: () => null }) as unknown as CapabilitiesApi)
  const toasts = useToastStore()
  const viewPermissions = useViewPermissionsStore()
  const navigation = useNavigationStore()

  const loading = ref(true)
  const loadFailed = ref(false)
  const items = ref<CapabilityCatalogItem[]>([])
  const pendingRequests = ref<AccessRequest[]>([])
  const capabilitiesForModal = ref<AdminCapability[]>([])
  const detail = ref<CapabilityDetail | null>(null)
  const detailLoading = ref(false)
  const detailError = ref<string | null>(null)

  const filters = ref<CapabilityFilters>({ ...EMPTY_CAPABILITY_FILTERS })
  const pageSize = ref(CAPABILITY_DEFAULT_PAGE_SIZE)
  const pageIndex = ref(0)

  const pendingCount = computed(() => pendingRequestTotal(items.value))
  const pendingCapabilitiesCount = computed(() => countPending(items.value))

  const filteredItems = computed(() =>
    [...items.value]
      .filter((item) => matchesCapabilityFilters(item, filters.value))
      .sort((a, b) => a.ref.localeCompare(b.ref)),
  )

  const pageCount = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / pageSize.value)))
  const pagedItems = computed(() => {
    const index = Math.min(pageIndex.value, pageCount.value - 1)
    const start = index * pageSize.value
    return filteredItems.value.slice(start, start + pageSize.value)
  })

  const providerOptions = computed(() => {
    const ids = new Set(items.value.map((item) => item.provider.plugin_id))
    return [...ids].sort().map((id) => {
      const name = items.value.find((item) => item.provider.plugin_id === id)?.provider.plugin_name
      return { value: id, label: name ? `${name} (${id})` : id }
    })
  })

  function setPageIndex(next: number): void {
    pageIndex.value = Math.min(Math.max(0, next), pageCount.value - 1)
  }

  function resetFilters(): void {
    filters.value = { ...EMPTY_CAPABILITY_FILTERS }
    pageIndex.value = 0
  }

  async function load(): Promise<void> {
    loading.value = items.value.length === 0
    try {
      const [catalog, requests] = await Promise.all([
        api.listCapabilities(),
        api.listAccessRequests({ state: 'pending' }),
      ])
      items.value = catalog.items
      pendingRequests.value = requests.items
      loadFailed.value = false
      navigation.setPendingPermissionRequests(requests.items.length)
    } catch {
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  async function loadCapabilitiesForModal(): Promise<void> {
    if (capabilitiesForModal.value.length > 0) return
    try {
      const response = await api.listPermissionCapabilities()
      capabilitiesForModal.value = response.items
    } catch {
      capabilitiesForModal.value = []
    }
  }

  async function openDetail(ref: string): Promise<void> {
    detailLoading.value = true
    detailError.value = null
    try {
      detail.value = await api.getCapability(ref)
    } catch {
      detailError.value = translate('capabilities.error.generic')
      detail.value = null
    } finally {
      detailLoading.value = false
    }
  }

  function closeDetail(): void {
    detail.value = null
    detailError.value = null
  }

  async function refreshDetail(): Promise<void> {
    if (detail.value) await openDetail(detail.value.ref)
  }

  function errorMessage(error: unknown): string {
    const code = (error as { code?: string }).code
    if (code === 'NETWORK') return translate('permissions.error.network')
    if (code === 'VALIDATION_FAILED') return translate('permissions.error.validation')
    if (code === 'NOT_FOUND') return translate('permissions.error.notFound')
    return translate('permissions.error.generic')
  }

  async function decideRequest(
    request: AccessRequest,
    granted: boolean,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<boolean> {
    try {
      if (granted) {
        await api.grantAccessRequest(request.request_id, {
          dangerousConfirmed: options?.dangerousConfirmed === true,
        })
      } else {
        await api.rejectAccessRequest(request.request_id)
      }
      toasts.show({
        level: 'success',
        message: translate(granted ? 'capabilities.decision.grant.success' : 'capabilities.decision.reject.success'),
      })
      viewPermissions.invalidate()
      await Promise.all([load(), refreshDetail()])
      return true
    } catch (error) {
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      return false
    }
  }

  return {
    loading,
    loadFailed,
    items,
    pendingRequests,
    capabilitiesForModal,
    detail,
    detailLoading,
    detailError,
    filters,
    pageSize,
    pageIndex,
    pendingCount,
    pendingCapabilitiesCount,
    filteredItems,
    pagedItems,
    pageCount,
    providerOptions,
    hasActiveFilters: computed(() => hasActiveFilters(filters.value)),
    load,
    loadCapabilitiesForModal,
    openDetail,
    closeDetail,
    refreshDetail,
    setPageIndex,
    resetFilters,
    decideRequest,
  }
}
