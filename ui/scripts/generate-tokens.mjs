/**
 * Generate `src/styles/tokens.css` and `src/tokens/generated.ts` from the
 * machine source of truth (TOKEN-003). Run with `pnpm --dir ui generate:tokens`.
 * Generated files must be committed; `verify-tokens.mjs` checks them on build.
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import {
  DEFAULT_CSS_PATH,
  DEFAULT_TOKENS_PATH,
  DEFAULT_TS_PATH,
  readTokens,
  renderTokensCss,
  renderTokensTs,
} from './token-pipeline.mjs'

const document = readTokens(DEFAULT_TOKENS_PATH)
for (const [target, content] of [
  [DEFAULT_CSS_PATH, renderTokensCss(document)],
  [DEFAULT_TS_PATH, renderTokensTs(document)],
]) {
  mkdirSync(path.dirname(target), { recursive: true })
  writeFileSync(target, content, 'utf8')
  process.stdout.write(`Generated ${target} from ${DEFAULT_TOKENS_PATH}\n`)
}
