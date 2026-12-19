/**
 * Safe Markdown subset used by `DsMarkdown` (15-09 §5.2).
 *
 * The parser only ever produces inert structures (text, marks, an internal
 * href). No HTML string is built, so no plugin content can become markup:
 * the component renders these structures through Vue text interpolation.
 */

/** Resolved Markdown is bounded to 8 KiB (15-08 §2.5). */
export const MAX_MARKDOWN_LENGTH = 8192

export interface MarkdownToken {
  text: string
  strong: boolean
  em: boolean
  code: boolean
  href?: string
}

export type MarkdownBlock =
  | { type: 'heading'; level: number; tokens: MarkdownToken[] }
  | { type: 'paragraph'; tokens: MarkdownToken[] }
  | { type: 'list'; ordered: boolean; items: MarkdownToken[][] }

/**
 * A link is internal when it is an absolute Host path (`/plugins/x`) and
 * carries no scheme, backslash, whitespace or control character.
 */
export function isSafeInternalHref(href: string): boolean {
  const value = href.trim()
  if (!value.startsWith('/') || value.startsWith('//')) return false
  // Control characters are exactly what we must reject in a href.
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001F\u007F\\\s]/.test(value)) return false
  return true
}

const INLINE_RE = /(`[^`]*`)|(\*\*[^*]+\*\*)|(\*[^*]+\*)|(_[^_]+_)|(\[[^\]]+\]\([^)]*\))/g

export function tokenizeInline(source: string): MarkdownToken[] {
  const tokens: MarkdownToken[] = []
  const pushText = (text: string): void => {
    if (text.length === 0) return
    const last = tokens[tokens.length - 1]
    if (last !== undefined && !last.code && !last.strong && !last.em && last.href === undefined) {
      last.text += text
      return
    }
    tokens.push({ text, strong: false, em: false, code: false })
  }
  let lastIndex = 0
  for (const match of source.matchAll(INLINE_RE)) {
    const index = match.index ?? 0
    pushText(source.slice(lastIndex, index))
    const raw = match[0]
    if (raw.startsWith('`')) {
      tokens.push({ text: raw.slice(1, -1), strong: false, em: false, code: true })
    } else if (raw.startsWith('**')) {
      tokens.push({ text: raw.slice(2, -2), strong: true, em: false, code: false })
    } else if (raw.startsWith('*')) {
      tokens.push({ text: raw.slice(1, -1), strong: false, em: true, code: false })
    } else if (raw.startsWith('_')) {
      tokens.push({ text: raw.slice(1, -1), strong: false, em: true, code: false })
    } else {
      const link = /^\[([^\]]+)\]\(([^)]*)\)$/.exec(raw)
      const label = link?.[1] ?? raw
      const href = link?.[2] ?? ''
      if (isSafeInternalHref(href)) {
        tokens.push({ text: label, strong: false, em: false, code: false, href })
      } else {
        // Refused link: the label stays readable, the target never becomes an href.
        pushText(label)
      }
    }
    lastIndex = index + raw.length
  }
  pushText(source.slice(lastIndex))
  return tokens
}

const HEADING_RE = /^(#{1,6})\s+(.*)$/
const LIST_ITEM_RE = /^\s*(?:([-*+])|(\d+)\.)\s+(.*)$/

/** Parse the bounded source into blocks (never HTML). */
export function parseMarkdown(source: string): MarkdownBlock[] {
  const lines = source.slice(0, MAX_MARKDOWN_LENGTH).replace(/\r\n?/g, '\n').split('\n')
  const result: MarkdownBlock[] = []
  let index = 0
  while (index < lines.length) {
    const line = lines[index] ?? ''
    if (line.trim().length === 0) {
      index += 1
      continue
    }
    const heading = HEADING_RE.exec(line)
    if (heading !== null) {
      result.push({
        type: 'heading',
        level: heading[1]?.length ?? 1,
        tokens: tokenizeInline(heading[2] ?? ''),
      })
      index += 1
      continue
    }
    const listItem = LIST_ITEM_RE.exec(line)
    if (listItem !== null) {
      const ordered = listItem[2] !== undefined
      const items: MarkdownToken[][] = []
      while (index < lines.length) {
        const current = lines[index] ?? ''
        const match = LIST_ITEM_RE.exec(current)
        if (match === null || (match[2] !== undefined) !== ordered) break
        items.push(tokenizeInline(match[3] ?? ''))
        index += 1
      }
      result.push({ type: 'list', ordered, items })
      continue
    }
    const paragraph: string[] = []
    while (index < lines.length) {
      const current = lines[index] ?? ''
      if (
        current.trim().length === 0 ||
        HEADING_RE.test(current) ||
        LIST_ITEM_RE.test(current)
      ) {
        break
      }
      paragraph.push(current.trim())
      index += 1
    }
    result.push({ type: 'paragraph', tokens: tokenizeInline(paragraph.join(' ')) })
  }
  return result
}
