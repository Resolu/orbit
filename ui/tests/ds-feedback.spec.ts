import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsToastHost from '@/components/ds/feedback/DsToastHost.vue'
import { useToastStore } from '@/stores/toasts'

afterEach(() => {
  vi.useRealTimers()
})

describe('toasts (TOAST-001..005, A11Y-015)', () => {
  it('keeps at most three toasts and drops the oldest non-critical one', () => {
    const store = useToastStore()
    store.show({ level: 'info', message: 'one' })
    store.show({ level: 'info', message: 'two' })
    store.show({ level: 'info', message: 'three' })
    store.show({ level: 'info', message: 'four' })

    expect(store.count).toBe(3)
    expect(store.toasts.map((toast) => toast.message)).toEqual(['two', 'three', 'four'])
  })

  it('dismisses an info toast after exactly 5 s', () => {
    vi.useFakeTimers()
    const store = useToastStore()
    store.show({ level: 'info', message: 'saved' })
    vi.advanceTimersByTime(4999)
    expect(store.count).toBe(1)
    vi.advanceTimersByTime(1)
    expect(store.count).toBe(0)
  })

  it('gives errors at least 8 s and keeps critical errors until closed', () => {
    vi.useFakeTimers()
    const store = useToastStore()
    store.show({ level: 'error', message: 'failed' })
    vi.advanceTimersByTime(7999)
    expect(store.count).toBe(1)
    vi.advanceTimersByTime(1)
    expect(store.count).toBe(0)

    store.show({ level: 'error', message: 'critical', critical: true })
    vi.advanceTimersByTime(60_000)
    expect(store.count).toBe(1)
    expect(store.toasts[0]?.durationMs).toBeNull()
  })

  it('pauses the countdown on hover and resumes it', () => {
    vi.useFakeTimers()
    const store = useToastStore()
    const id = store.show({ level: 'info', message: 'hover' })
    vi.advanceTimersByTime(2000)
    store.pause(id)
    vi.advanceTimersByTime(60_000)
    expect(store.count).toBe(1)
    store.resume(id)
    vi.advanceTimersByTime(5000)
    expect(store.count).toBe(0)
  })

  it('renders a labelled live region and closes the focused toast with Escape', async () => {
    const store = useToastStore()
    const id = store.show({ level: 'info', title: 'Saved', message: 'Plugin list updated' })
    store.show({ level: 'error', message: 'Core unreachable' })
    const wrapper = mount(DsToastHost, { attachTo: document.body })

    const region = wrapper.find('[data-testid="toast-region"]')
    expect(region.attributes('aria-label')).toBe('Notifications')
    const info = wrapper.find(`[data-testid="toast-${id}"]`)
    expect(info.attributes('role')).toBe('status')
    expect(info.attributes('aria-live')).toBe('polite')
    expect(info.find('button').attributes('aria-label')).toContain('Saved')

    const error = wrapper.findAll('.ds-toast').at(-1)
    expect(error?.attributes('role')).toBe('alert')
    expect(error?.attributes('aria-live')).toBe('assertive')

    await info.trigger('keydown', { key: 'Escape' })
    expect(store.toasts.map((toast) => toast.id)).not.toContain(id)
  })
})

describe('confirmation dialog (CONFIRM-002..004)', () => {
  it('starts on Cancel, traps Tab and cancels on Escape', async () => {
    const wrapper = mount(DsConfirmationDialog, {
      attachTo: document.body,
      props: {
        open: true,
        title: 'Delete agent?',
        description: 'Irreversible.',
        confirmLabel: 'Delete agent',
      },
    })
    await flushPromises()
    await nextTick()

    const buttons = wrapper.findAll('.ds-dialog__actions button')
    expect(document.activeElement).toBe(buttons[0]?.element)
    expect(buttons[0]?.text()).toBe('Cancel')

    ;(buttons[1]?.element as HTMLElement).focus()
    await wrapper.find('.ds-dialog').trigger('keydown', { key: 'Tab' })
    expect(document.activeElement).toBe(buttons[0]?.element)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.emitted('cancel')).toHaveLength(1)
  })

  it('requires the exact name before enabling a reinforced destructive action', async () => {
    const wrapper = mount(DsConfirmationDialog, {
      attachTo: document.body,
      props: {
        open: true,
        title: 'Reset configuration?',
        confirmLabel: 'Reset configuration',
        requireText: 'reset',
      },
    })
    await flushPromises()
    const confirm = wrapper.findAll('.ds-dialog__actions button')[1]
    expect(confirm?.attributes('disabled')).toBeDefined()

    await wrapper.find('input').setValue('Reset')
    expect(confirm?.attributes('disabled')).toBeDefined()
    await wrapper.find('input').setValue('reset')
    expect(confirm?.attributes('disabled')).toBeUndefined()

    await confirm?.trigger('click')
    expect(wrapper.emitted('confirm')).toHaveLength(1)
  })
})

describe('inline feedback', () => {
  it('announces errors assertively, info politely and never colour alone', () => {
    const error = mount(DsAlert, {
      props: { level: 'error', title: 'Failure', description: 'Core unreachable' },
    })
    expect(error.attributes('role')).toBe('alert')
    expect(error.attributes('aria-live')).toBe('assertive')
    expect(error.find('.ds-alert__icon').exists()).toBe(true)

    const info = mount(DsAlert, { props: { level: 'info', title: 'Information' } })
    expect(info.attributes('role')).toBe('status')
    expect(info.attributes('aria-live')).toBe('polite')
  })

  it('offers a retry action on the error state', async () => {
    const wrapper = mount(DsErrorState, {
      props: { description: 'The list could not be loaded.' },
    })
    expect(wrapper.attributes('role')).toBe('alert')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})
