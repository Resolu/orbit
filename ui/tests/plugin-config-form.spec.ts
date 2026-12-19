/**
 * Prompt 15-10 — generated plugin configuration form: schema-driven fields,
 * masked secrets never pre-filled, per-field errors, revision conflict and the
 * sensitive-change confirmation.
 */
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import PluginConfigForm from '@/components/plugins/PluginConfigForm.vue'
import { CoreApiError } from '@/services/core-api'
import type { PluginConfigSnapshot } from '@/types/core-api'

const REVISION = 'b'.repeat(64)

const SCHEMA = {
  type: 'object',
  additionalProperties: false,
  properties: {
    mode: { type: 'string', enum: ['fast', 'thorough'], title: 'Mode' },
    max_notes: { type: 'integer', minimum: 1, maximum: 500, description: 'Upper bound' },
    enabled: { type: 'boolean' },
    prompt: { type: 'string', maxLength: 400 },
    api_key: { type: 'string', format: 'password', writeOnly: true },
    nested: {
      type: 'object',
      properties: { label: { type: 'string' } },
    },
  },
}

function snapshot(overrides: Partial<PluginConfigSnapshot> = {}): PluginConfigSnapshot {
  return {
    plugin_id: 'demo',
    config: {
      mode: 'fast',
      max_notes: 50,
      enabled: true,
      prompt: 'hello',
      api_key: '***',
      nested: { label: 'x' },
    },
    revision: REVISION,
    schema: SCHEMA,
    defaults: { max_notes: 50 },
    source: '/tmp/config.toml',
    ...overrides,
  }
}

function mountForm(options: {
  getConfig?: () => Promise<PluginConfigSnapshot>
  saveConfig?: (...args: unknown[]) => Promise<{
    saved: boolean
    revision: string
    config: Record<string, unknown>
  }>
} = {}) {
  return mount(PluginConfigForm, {
    props: {
      pluginId: 'demo',
      getConfig: vi.fn(options.getConfig ?? (async () => snapshot())),
      saveConfig: vi.fn(
        options.saveConfig ??
          (async () => ({ saved: true, revision: REVISION, config: { max_notes: 100 } })),
      ),
    },
    global: {
      stubs: {
        DsConfirmationDialog: {
          props: ['open'],
          emits: ['confirm', 'cancel'],
          template:
            '<div v-if="open" data-confirm><button data-confirm-yes @click="$emit(\'confirm\')">ok</button></div>',
        },
        Teleport: true,
      },
    },
  })
}

describe('PluginConfigForm', () => {
  it('renders a control per schema type and never pre-fills a secret', async () => {
    const wrapper = mountForm()
    await flushPromises()
    expect(wrapper.find('[data-field="mode"]').exists()).toBe(true)
    expect(wrapper.find('[data-field="max_notes"]').exists()).toBe(true)
    expect(wrapper.find('[data-field="enabled"]').exists()).toBe(true)
    expect(wrapper.find('[data-field="prompt"] textarea').exists()).toBe(true)
    expect(wrapper.find('[data-field="nested.label"]').exists()).toBe(true)
    const secret = wrapper.find('[data-field="api_key"] input')
    expect(secret.attributes('type')).toBe('password')
    expect((secret.element as HTMLInputElement).value).toBe('')
    expect(secret.attributes('placeholder')).toContain('Leave empty')
    expect(wrapper.text()).not.toContain('***')
  })

  it('saves only the dirty fields with the loaded revision', async () => {
    const save = vi.fn(async () => ({
      saved: true,
      revision: REVISION,
      config: { max_notes: 100 },
    }))
    const wrapper = mountForm({ saveConfig: save })
    await flushPromises()
    await wrapper.find('[data-field="max_notes"] input').setValue('100')
    await wrapper.find('[data-config-save]').trigger('click')
    await flushPromises()
    expect(save).toHaveBeenCalledWith('demo', { max_notes: 100 }, REVISION)
    expect(wrapper.find('[data-config-saved]').exists()).toBe(true)
  })

  it('resets the draft to the loaded values', async () => {
    const wrapper = mountForm()
    await flushPromises()
    await wrapper.find('[data-field="max_notes"] input').setValue('100')
    await wrapper.find('[data-config-reset]').trigger('click')
    const input = wrapper.find('[data-field="max_notes"] input').element as HTMLInputElement
    expect(input.value).toBe('50')
  })

  it('surfaces a revision conflict with reload instead of overwriting', async () => {
    const wrapper = mountForm({
      saveConfig: async () => {
        throw new CoreApiError({
          code: 'VALIDATION_FAILED',
          message: 'conflict',
          status: 409,
          details: { reason: 'conflict' },
        })
      },
    })
    await flushPromises()
    await wrapper.find('[data-field="max_notes"] input').setValue('100')
    await wrapper.find('[data-config-save]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-config-conflict]').exists()).toBe(true)
  })

  it('maps typed violations to their fields', async () => {
    const wrapper = mountForm({
      saveConfig: async () => {
        throw new CoreApiError({
          code: 'VALIDATION_FAILED',
          message: 'invalid',
          status: 422,
          details: {
            violations: [{ path: 'max_notes', message: 'must be <= 500' }],
          },
        })
      },
    })
    await flushPromises()
    await wrapper.find('[data-field="max_notes"] input').setValue('900')
    await wrapper.find('[data-config-save]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-field="max_notes"]').text()).toContain('must be <= 500')
  })

  it('confirms before writing a secret', async () => {
    const save = vi.fn(async () => ({ saved: true, revision: REVISION, config: {} }))
    const wrapper = mountForm({ saveConfig: save })
    await flushPromises()
    await wrapper.find('[data-field="api_key"] input').setValue('s3cr3t')
    await wrapper.find('[data-config-save]').trigger('click')
    expect(save).not.toHaveBeenCalled()
    expect(wrapper.find('[data-confirm]').exists()).toBe(true)
    await wrapper.find('[data-confirm-yes]').trigger('click')
    await flushPromises()
    expect(save).toHaveBeenCalledWith('demo', { api_key: 's3cr3t' }, REVISION)
  })

  it('shows the honest empty state when no schema is declared', async () => {
    const wrapper = mountForm({
      getConfig: async () => snapshot({ schema: null }),
    })
    await flushPromises()
    expect(wrapper.find('[data-plugin-config]').text()).toContain('No configuration schema')
  })
})
