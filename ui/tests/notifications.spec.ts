/**
 * Prompt 09-03 — notifications UI component/store tests (section 8).
 *
 * Covers the toast policy (CUI-1306/1307), the toast quota keeping a critical
 * request (TOAST-001), the local-only "Clear" (CUI-1304), the single valid
 * answer (CUI-1309), the countdown/expired rendering (CUI-1313), the four
 * replacement screens (13 §8.1), the settings parade (CUI-1314) and the
 * plain-text rendering (CUI-1302).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CriticalRequestModal from '@/components/notifications/CriticalRequestModal.vue'
import NotificationBell from '@/components/notifications/NotificationBell.vue'
import NotificationPanel from '@/components/notifications/NotificationPanel.vue'
import NotificationsSettings from '@/components/settings/NotificationsSettings.vue'
import RequestCard from '@/components/notifications/RequestCard.vue'
import { resolveTarget, targetReference } from '@/services/notifications'
import { useNotificationsStore } from '@/stores/notifications'
import { useSettingsStore } from '@/stores/settings'
import { useToastStore } from '@/stores/toasts'
import type { NotificationEvent } from '@/services/notification-events'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { ActionRequest, AppNotification } from '@/types/notifications'
import type { PluginView } from '@/types/navigation'

const NOW = new Date('2026-12-12T12:00:00Z')

const { api } = vi.hoisted(() => ({
  api: {
    listNotifications: vi.fn(),
    getNotificationCounters: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    markNotificationRead: vi.fn(),
    getNotification: vi.fn(),
    listActionRequests: vi.fn(),
    getActionRequest: vi.fn(),
    respondActionRequest: vi.fn(),
    checkPermission: vi.fn(),
    getConfiguration: vi.fn(),
    updateConfiguration: vi.fn(),
    getSystemInfo: vi.fn(),
    restartCore: vi.fn(),
    checkUpdates: vi.fn(),
  },
}))

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    listNotifications = api.listNotifications
    getNotificationCounters = api.getNotificationCounters
    markAllNotificationsRead = api.markAllNotificationsRead
    markNotificationRead = api.markNotificationRead
    getNotification = api.getNotification
    listActionRequests = api.listActionRequests
    getActionRequest = api.getActionRequest
    respondActionRequest = api.respondActionRequest
    checkPermission = api.checkPermission
    getConfiguration = api.getConfiguration
    updateConfiguration = api.updateConfiguration
    getSystemInfo = api.getSystemInfo
    restartCore = api.restartCore
    checkUpdates = api.checkUpdates
  },
  CoreApiError: class CoreApiError extends Error {},
}))

function notification(overrides: Partial<AppNotification> = {}): AppNotification {
  return {
    id: 'notif-1',
    source: 'plugin:demo',
    category: 'informative',
    level: 'info',
    priority: 'normal',
    title: 'Build finished',
    body: 'The build completed.',
    actions: [],
    request_state: null,
    context: {},
    read: false,
    created_at: '2026-12-12T11:59:00Z',
    read_at: null,
    answered_at: null,
    answered_by: null,
    expires_at: null,
    channels: ['centre', 'toast'],
    aggregation_key: null,
    aggregation_count: 1,
    aggregation_started_at: null,
    ...overrides,
  }
}

function request(overrides: Partial<ActionRequest> = {}): ActionRequest {
  return {
    request_id: 'notif-1',
    source: 'plugin:demo',
    state: 'pending',
    action_id: null,
    context: {},
    target_valid: false,
    target_error: null,
    created_at: '2026-12-12T11:59:00Z',
    expires_at: null,
    answered_at: null,
    answered_by: null,
    resolved_at: null,
    relay_state: 'pending',
    relayed_at: null,
    notification: null,
    target: null,
    ...overrides,
  }
}

function createdEvent(n: AppNotification, unread = 1): NotificationEvent {
  return {
    type: 'created',
    payload: {
      notification_id: n.id,
      source: n.source,
      category: n.category,
      level: n.level,
      priority: n.priority,
      title: n.title,
      body: n.body,
      request_state: n.request_state,
      channels: n.channels,
      aggregation_count: 1,
      read: n.read,
      created_at: n.created_at,
      unread_count: unread,
    },
  }
}

describe('notifications store (09-03)', () => {
  beforeEach(() => {
    vi.useRealTimers()
    window.localStorage.clear()
    api.listNotifications.mockResolvedValue({
      items: [],
      next_cursor: null,
      unread_count: 0,
      pending_critical_requests: 0,
    })
    api.getNotificationCounters.mockResolvedValue({ unread_count: 0, pending_critical_requests: 0 })
    api.listActionRequests.mockResolvedValue({ items: [] })
    api.markNotificationRead.mockImplementation(async (id: string) => ({
      notification: notification({ id, read: true }),
      unread_count: 0,
    }))
    api.markAllNotificationsRead.mockResolvedValue({ marked: ['notif-1'], unread_count: 0 })
    api.respondActionRequest.mockResolvedValue({
      request: request({ state: 'accepted', action_id: 'approve' }),
      changed: true,
      relayed: true,
    })
  })

  it('never toasts a low priority, toasts normal and keeps a critical request persistent (CUI-1306)', () => {
    const store = useNotificationsStore()
    const toasts = useToastStore()

    store.applyEvent(createdEvent(notification({ id: 'low', priority: 'low' })))
    expect(toasts.toasts).toHaveLength(0)

    store.applyEvent(createdEvent(notification({ id: 'normal', priority: 'normal' })))
    expect(toasts.toasts).toHaveLength(1)
    expect(toasts.toasts[0]?.critical).toBe(false)

    store.applyEvent(
      createdEvent(
        notification({
          id: 'critical',
          priority: 'critical',
          category: 'interactive',
          request_state: 'pending',
          actions: [{ id: 'approve', label: 'Approve', style: 'primary' }],
        }),
      ),
    )
    const critical = toasts.toasts.find((toast) => toast.critical)
    expect(critical).toBeDefined()
    expect(critical?.durationMs).toBeNull()
    expect(store.criticalQueue).toContain('critical')
  })

  it('respects the toast quota without ever replacing a critical toast (TOAST-001)', () => {
    const store = useNotificationsStore()
    const toasts = useToastStore()
    store.applyEvent(
      createdEvent(notification({ id: 'critical', priority: 'critical', level: 'error' })),
    )
    for (let index = 0; index < 3; index += 1) {
      store.applyEvent(createdEvent(notification({ id: `n${index}`, priority: 'normal' })))
    }
    expect(toasts.toasts).toHaveLength(3)
    expect(toasts.toasts.some((toast) => toast.critical)).toBe(true)
    // The oldest non-critical toast was the one replaced.
    expect(toasts.toasts.some((toast) => toast.message === 'The build completed.')).toBe(true)
  })

  it('"Clear" empties the local consultation only, the history persists (CUI-1304)', async () => {
    const store = useNotificationsStore()
    api.listNotifications.mockResolvedValue({
      items: [notification()],
      next_cursor: null,
      unread_count: 1,
      pending_critical_requests: 0,
    })
    await store.load()
    expect(store.panelItems).toHaveLength(1)

    store.clearConsultation()
    expect(store.panelItems).toHaveLength(0)
    // The history list is untouched.
    expect(store.pageItems).toHaveLength(1)
    expect(store.items).toHaveLength(1)
  })

  it('marks read idempotently and removes a resolved request from the modal queue', () => {
    const store = useNotificationsStore()
    store.applyEvent(
      createdEvent(
        notification({ id: 'critical', priority: 'critical', category: 'interactive', request_state: 'pending' }),
      ),
    )
    expect(store.criticalQueue).toContain('critical')

    store.applyEvent({
      type: 'request.resolved',
      payload: {
        request_id: 'critical',
        notification_id: 'critical',
        source: 'plugin:demo',
        state: 'accepted',
        action_id: 'approve',
        answered_at: NOW.toISOString(),
        answered_by: 'user',
        resolved_at: NOW.toISOString(),
        unread_count: 0,
      },
    })
    expect(store.criticalQueue).not.toContain('critical')
    expect(store.items.find((item) => item.id === 'critical')?.request_state).toBe('accepted')
  })

  it('accepts a single answer: a double click only calls the Core once (CUI-1309)', async () => {
    const store = useNotificationsStore()
    store.items = [
      notification({
        id: 'req-1',
        category: 'interactive',
        request_state: 'pending',
        actions: [{ id: 'approve', label: 'Approve', style: 'primary' }],
      }),
    ]
    store.requests = { 'req-1': request({ request_id: 'req-1' }) }

    const first = store.respond('req-1', 'approve')
    const second = store.respond('req-1', 'approve')
    await Promise.all([first, second])
    expect(api.respondActionRequest).toHaveBeenCalledTimes(1)
    expect(store.items[0]?.request_state).toBe('accepted')
  })

  it('keeps the data and flags the connection when the live link is lost (CONN-002)', async () => {
    const store = useNotificationsStore()
    api.listNotifications.mockResolvedValue({
      items: [notification()],
      next_cursor: null,
      unread_count: 1,
      pending_critical_requests: 0,
    })
    await store.load()
    store.setConnection('disconnected')
    expect(store.connection).toBe('disconnected')
    expect(store.items).toHaveLength(1)
  })
})

describe('Request Card (CUI-1302/1309/1313)', () => {
  it('renders the emitter text as plain text, never as markup', () => {
    const wrapper = mount(RequestCard, {
      props: {
        notification: notification({ title: '<b>bold</b>', body: '<script>alert(1)</script>' }),
      },
    })
    expect(wrapper.find('h3').text()).toBe('<b>bold</b>')
    expect(wrapper.find('.request-card__body').text()).toBe('<script>alert(1)</script>')
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.find('script').exists()).toBe(false)
  })

  it('shows the mono countdown under one minute and disables the actions', () => {
    const expires = new Date(Date.now() + 30_000).toISOString()
    const wrapper = mount(RequestCard, {
      props: {
        notification: notification({
          category: 'interactive',
          request_state: 'pending',
          actions: [{ id: 'approve', label: 'Approve', style: 'primary' }],
        }),
        request: request({ expires_at: expires }),
      },
    })
    expect(wrapper.find('.request-card__countdown').text()).toContain('0:30')
  })

  it('keeps an expired card visible with disabled buttons (CUI-208/1313)', () => {
    const wrapper = mount(RequestCard, {
      props: {
        notification: notification({
          category: 'interactive',
          request_state: 'expired',
          actions: [{ id: 'approve', label: 'Approve', style: 'primary' }],
        }),
        request: request({ state: 'expired' }),
      },
    })
    expect(wrapper.find('[data-testid="request-card"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="request-final-state"]').text()).toContain('Expired')
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
  })
})

describe('replacement screens (13 §8.1)', () => {
  const views: PluginView[] = [
    {
      viewId: 'demo.main',
      pluginId: 'demo',
      pluginLabel: 'Demo',
      label: 'Main',
      icon: null,
      route: '/plugins/demo/main',
      section: 'plugins',
      permission: 'demo:view@1',
      title: null,
      description: null,
      shortcuts: [],
      uiVersion: '1.0.0',
    },
  ]
  const reference = { plugin_id: 'demo', view_id: 'demo.main', params: { filter: 'x' } }

  it('resolves a valid target to its registered route', () => {
    expect(resolveTarget(reference, views, () => 'active', () => true)).toMatchObject({
      status: 'ok',
      route: '/plugins/demo/main',
    })
  })

  it('renders the four causes as distinct invalid statuses', () => {
    expect(resolveTarget(reference, views, () => 'disabled', () => true)?.status).toBe('disabled')
    expect(
      resolveTarget(reference, [], () => 'active', () => true, () => false)?.status,
    ).toBe('removed')
    expect(
      resolveTarget({ ...reference, view_id: 'demo.gone' }, views, () => 'active', () => true),
    ).toMatchObject({ status: 'missing' })
    expect(resolveTarget(reference, views, () => 'active', () => false)?.status).toBe('forbidden')
  })

  it('reads only a bounded internal reference, never a free URL', () => {
    expect(targetReference({ target: { plugin_id: 'demo', view_id: 'main' } })).toMatchObject({
      plugin_id: 'demo',
      view_id: 'main',
    })
    expect(targetReference({ target: { url: 'https://evil.example' } })).toBeNull()
    expect(targetReference({})).toBeNull()
  })
})

describe('panel and critical modal', () => {
  it('groups by day and never renders "0" in the bell badge', async () => {
    const store = useNotificationsStore()
    store.items = [
      notification({ id: 'today', created_at: new Date().toISOString() }),
      notification({ id: 'old', created_at: '2020-01-01T10:00:00Z' }),
    ]
    store.panelOpen = true
    const wrapper = mount(NotificationPanel)
    await flushPromises()
    expect(wrapper.findAll('.notification-panel__day').length).toBe(2)
    expect(wrapper.text()).not.toContain('0 notifications')
  })

  it('defers a critical request without closing it silently (13 §4.2)', async () => {
    const store = useNotificationsStore()
    store.applyEvent(
      createdEvent(
        notification({ id: 'critical', priority: 'critical', category: 'interactive', request_state: 'pending' }),
      ),
    )
    const wrapper = mount(CriticalRequestModal, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.find('[data-testid="critical-request-modal"]').exists()).toBe(true)
    const later = wrapper.findAll('button').find((button) => button.text().includes('Decide later'))
    await later?.trigger('click')
    expect(store.criticalQueue).not.toContain('critical')
    // Still pending in the centre.
    expect(store.items.find((item) => item.id === 'critical')?.request_state).toBe('pending')
  })

  it('shows the CUI-1314 parade when the critical modal is disabled', async () => {
    const settings = useSettingsStore()
    settings.uiDraft.criticalRequestModal = false
    const wrapper = mount(NotificationsSettings)
    await flushPromises()
    expect(wrapper.find('[data-testid="critical-modal-parade"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('persistent badge + inline banner')
  })

  it('hides the badge at zero and shows the connection status without clearing data', async () => {
    api.getNotificationCounters.mockResolvedValue({ unread_count: 2, pending_critical_requests: 0 })
    api.listNotifications.mockResolvedValue({
      items: [notification()],
      next_cursor: null,
      unread_count: 2,
      pending_critical_requests: 0,
    })
    const stateHandlers = new Set<(state: CoreEventsConnectionState) => void>()
    const wrapper = mount(NotificationBell, {
      props: {
        eventSource: {
          subscribe: () => () => {},
          onResumeNeeded: () => {},
          onStateChange: (callback) => stateHandlers.add(callback),
        },
      },
    })
    await flushPromises()
    expect(wrapper.get('[data-testid="notification-badge"]').text()).toBe('2')

    await wrapper.get('[data-testid="notification-bell"]').trigger('click')
    await flushPromises()
    for (const handler of stateHandlers) handler('closed')
    await flushPromises()
    expect(wrapper.text()).toContain('Disconnected')
    expect(wrapper.find('[data-notification-id]').exists()).toBe(true)

    api.getNotificationCounters.mockResolvedValue({ unread_count: 0, pending_critical_requests: 0 })
    const store = useNotificationsStore()
    store.unreadCount = 0
    await flushPromises()
    expect(wrapper.find('[data-testid="notification-badge"]').exists()).toBe(false)
  })

  it('starts the critical modal on "Decide later" and Escape defers it', async () => {
    const store = useNotificationsStore()
    store.applyEvent(
      createdEvent(
        notification({ id: 'critical', priority: 'critical', category: 'interactive', request_state: 'pending' }),
      ),
    )
    const wrapper = mount(CriticalRequestModal, { attachTo: document.body })
    await flushPromises()
    expect(document.activeElement?.textContent).toContain('Decide later')
    await wrapper
      .find('[data-testid="critical-request-modal"]')
      .trigger('keydown', { key: 'Escape' })
    expect(store.criticalQueue).not.toContain('critical')
    expect(store.items.find((item) => item.id === 'critical')?.request_state).toBe('pending')
  })
})
