/**
 * Build-time token synchronization check (TOKEN-003, V-01).
 *
 * Fails loudly when:
 *  - a token from tokens.json is missing from the generated CSS,
 *  - a CSS variable is unknown or altered (stale/forged generation),
 *  - a density alias no longer maps to the layout tokens,
 *  - a source file uses a hard-coded colour instead of a semantic token.
 *
 * Accepts --tokens/--css/--root so the failure cases can be tested in isolation.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import {
  DEFAULT_CSS_PATH,
  DEFAULT_SOURCE_ROOT,
  DEFAULT_TOKENS_PATH,
  DEFAULT_TS_PATH,
  flattenTokens,
  parseDeclarations,
  readTokens,
  renderTokensCss,
  renderTokensTs,
} from './token-pipeline.mjs'

function argument(name, fallback) {
  const index = process.argv.indexOf(`--${name}`)
  if (index === -1) return fallback
  const value = process.argv[index + 1]
  if (!value || value.startsWith('--')) {
    throw new Error(`Missing value for --${name}`)
  }
  return value
}

function* sourceFiles(root) {
  for (const entry of readdirSync(root)) {
    const full = path.join(root, entry)
    if (statSync(full).isDirectory()) {
      yield* sourceFiles(full)
    } else if (/\.(?:vue|ts|css)$/.test(entry) && !['tokens.css', 'generated.ts'].includes(entry)) {
      yield full
    }
  }
}

const HARDCODED_COLOR = /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(/i

export function verify(options) {
  const tokensPath = options.tokens ?? DEFAULT_TOKENS_PATH
  const cssPath = options.css ?? DEFAULT_CSS_PATH
  const sourceRoot = options.root ?? DEFAULT_SOURCE_ROOT
  const document = readTokens(tokensPath)
  const tokens = flattenTokens(document)

  let css
  try {
    css = readFileSync(cssPath, 'utf8')
  } catch (error) {
    throw new Error(`Generated CSS ${cssPath} is missing: ${error.message}`)
  }

  const expected = parseDeclarations(renderTokensCss(document))
  const actual = parseDeclarations(css)
  const errors = []

  const tsPath = options.ts ?? DEFAULT_TS_PATH
  let generatedTs
  try {
    generatedTs = readFileSync(tsPath, 'utf8')
  } catch (error) {
    errors.push(`Generated TypeScript tokens ${tsPath} is missing: ${error.message}`)
  }
  if (generatedTs !== undefined && generatedTs !== renderTokensTs(document)) {
    errors.push(`generated token constants ${tsPath} are out of sync with tokens.json`)
  }

  for (const [name, value] of expected) {
    if (!actual.has(name)) {
      errors.push(`missing token ${name}`)
    } else if (actual.get(name) !== value) {
      errors.push(`altered token ${name}: expected "${value}", found "${actual.get(name)}"`)
    }
  }
  for (const name of actual.keys()) {
    if (!expected.has(name)) {
      errors.push(`unknown token ${name} (tokens.json source has no such entry)`)
    }
  }

  const densities = [
    ['--orbit-density-row-height: var(--orbit-layout-row-default)', 'default'],
    ['--orbit-density-row-height: var(--orbit-layout-row-compact)', 'compact'],
    ['--orbit-density-row-height: var(--orbit-layout-row-comfortable)', 'comfortable'],
  ]
  for (const [declaration, density] of densities) {
    if (!css.includes(declaration)) {
      errors.push(`density ${density} is not mapped to its layout token`)
    }
  }

  if (sourceRoot) {
    for (const file of sourceFiles(sourceRoot)) {
      const lines = readFileSync(file, 'utf8').split('\n')
      lines.forEach((line, index) => {
        if (!line.trimStart().startsWith('*') && HARDCODED_COLOR.test(line)) {
          errors.push(`hard-coded colour in ${file}:${index + 1} (V-01 / TOKEN-001)`)
        }
      })
    }
  }

  if (tokens.size === 0) {
    errors.push('tokens.json contains no tokens')
  }
  if (errors.length > 0) {
    throw new Error(`Token synchronization failed (${errors.length}):\n- ${errors.join('\n- ')}`)
  }
  return { tokens: tokens.size, cssPath }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  try {
    const result = verify({
      tokens: argument('tokens', undefined),
      css: argument('css', undefined),
      root: argument('root', DEFAULT_SOURCE_ROOT),
      ts: argument('ts', undefined),
    })
    process.stdout.write(`Token synchronization OK: ${result.tokens} tokens -> ${result.cssPath}\n`)
  } catch (error) {
    process.stderr.write(`${error.message}\n`)
    process.exitCode = 1
  }
}
