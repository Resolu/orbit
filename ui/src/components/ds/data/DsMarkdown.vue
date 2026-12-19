<script setup lang="ts">
/**
 * DsMarkdown (15-09 §5.2) — safe rendering of a bounded Markdown subset.
 *
 * SEC-006: the source is plugin content, i.e. data. It is parsed into an
 * inert structure and rendered through Vue text interpolation only; no
 * `v-html`, no raw HTML construction. Supported: headings, paragraphs,
 * unordered/ordered lists, strong/emphasis, inline code and internal links
 * (a href starting with a single `/`). External or scheme links
 * (`javascript:`, `http:`, …) are refused and rendered as plain text.
 */
import { computed, Fragment, h } from 'vue'

import {
  MAX_MARKDOWN_LENGTH,
  parseMarkdown,
  type MarkdownToken,
} from './markdown'

const props = withDefaults(defineProps<{ text: string; label?: string }>(), { label: '' })

/** Render inline tokens as real text nodes (never raw HTML). */
const InlineTokens = (inlineProps: { tokens: MarkdownToken[] }) =>
  h(
    Fragment,
    null,
    inlineProps.tokens.map((token) => {
      if (token.href !== undefined) {
        return h('a', { class: 'ds-markdown__link', href: token.href }, token.text)
      }
      if (token.code) return h('code', { class: 'ds-markdown__code' }, token.text)
      if (token.strong && token.em) {
        return h('strong', { class: 'ds-markdown__strong-em' }, token.text)
      }
      if (token.strong) return h('strong', null, token.text)
      if (token.em) return h('em', null, token.text)
      return token.text
    }),
  )

const boundedText = computed(() => props.text.slice(0, MAX_MARKDOWN_LENGTH))
const truncated = computed(() => props.text.length > MAX_MARKDOWN_LENGTH)
const blocks = computed(() => parseMarkdown(boundedText.value))
</script>

<template>
  <div
    class="ds-markdown"
    :aria-label="props.label || undefined"
    :data-truncated="truncated ? 'true' : undefined"
  >
    <template v-for="(block, blockIndex) in blocks" :key="blockIndex">
      <component
        :is="`h${block.level}`"
        v-if="block.type === 'heading'"
        class="ds-markdown__heading"
      >
        <InlineTokens :tokens="block.tokens" />
      </component>

      <ul v-else-if="block.type === 'list' && !block.ordered" class="ds-markdown__list">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <InlineTokens :tokens="item" />
        </li>
      </ul>

      <ol v-else-if="block.type === 'list'" class="ds-markdown__list">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <InlineTokens :tokens="item" />
        </li>
      </ol>

      <p v-else class="ds-markdown__paragraph">
        <InlineTokens :tokens="block.tokens" />
      </p>
    </template>
  </div>
</template>

<style scoped>
.ds-markdown {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  min-width: 0;
  color: var(--orbit-color-text-primary);
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
  overflow-wrap: anywhere;
}

.ds-markdown__heading {
  margin: var(--orbit-space-2) 0 0;
  font-size: var(--orbit-type-title-sm-size);
  font-weight: var(--orbit-type-title-sm-weight);
  line-height: var(--orbit-type-title-sm-line-height);
}

.ds-markdown__paragraph {
  margin: 0;
}

.ds-markdown__list {
  margin: 0;
  padding-left: var(--orbit-space-5);
}

.ds-markdown__code {
  padding: 0 var(--orbit-space-1);
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  background: var(--orbit-color-background-inset);
  border-radius: var(--orbit-radius-sm);
}

.ds-markdown__strong-em {
  font-style: italic;
  font-weight: 600;
}

.ds-markdown__link {
  color: var(--orbit-color-text-link);
  text-decoration: underline;
}
</style>
