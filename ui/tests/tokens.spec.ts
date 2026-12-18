import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const uiRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const tokensPath = resolve(uiRoot, '../documentation/design-system/tokens/tokens.json')
const cssPath = resolve(uiRoot, 'src/styles/tokens.css')
const tsPath = resolve(uiRoot, 'src/tokens/generated.ts')
const verifyScript = resolve(uiRoot, 'scripts/verify-tokens.mjs')
const source = readFileSync(tokensPath, 'utf8')
const css = readFileSync(cssPath, 'utf8')

function flatten(value: Record<string, unknown>, prefix = ''): Map<string, unknown> {
  const result = new Map<string, unknown>()
  for (const [key, child] of Object.entries(value)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (child !== null && typeof child === 'object' && !Array.isArray(child)) {
      for (const [nested, nestedValue] of flatten(child as Record<string, unknown>, path)) {
        result.set(nested, nestedValue)
      }
    } else {
      result.set(path, child)
    }
  }
  return result
}

function runVerify(args: string[]): string {
  try {
    return execFileSync(process.execPath, [verifyScript, ...args], {
      cwd: uiRoot,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    })
  } catch (error) {
    const failure = error as { stdout?: string; stderr?: string }
    return `${failure.stdout ?? ''}${failure.stderr ?? ''}`
  }
}

function tempWorkspace(): string {
  const root = existsSync('/tmp/opencode') ? '/tmp/opencode' : tmpdir()
  return mkdtempSync(join(root, 'orbit-tokens-'))
}

describe('token pipeline (TOKEN-003, V-01)', () => {
  const document = JSON.parse(source) as Record<string, unknown>
  const tokens = flatten(document['orbit'] as Record<string, unknown>)
  const declarations = new Map(
    [...css.matchAll(/(--orbit-[a-z0-9-]+)\s*:\s*([^;]+);/g)].map((match) => [
      match[1]!,
      match[2]!.trim(),
    ]),
  )

  it('exposes every token of tokens.json as an --orbit-* CSS variable', () => {
    expect(tokens.size).toBeGreaterThan(200)
    for (const path of tokens.keys()) {
      const expected = `--orbit-${path
        .replace(/^color\.(?:primitive|semantic)\./, 'color.')
        .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
        .replace(/\./g, '-')
        .toLowerCase()}`
      expect(declarations.has(expected), `missing CSS variable for ${path}`).toBe(true)
    }
  })

  it('keeps two layers: primitives are referenced by semantic values, not duplicated', () => {
    expect(css).toContain('Layer 1: primitives')
    expect(css).toContain('Layer 2: semantics')
    expect(declarations.get('--orbit-color-background-primary')).toBe(
      'var(--orbit-color-graphite-950)',
    )
    expect(declarations.get('--orbit-color-state-unknown-text')).toBe(
      'var(--orbit-color-text-muted)',
    )
  })

  it('defines the three densities as aliases over layout tokens', () => {
    expect(css).toContain('--orbit-density-row-height: var(--orbit-layout-row-compact)')
    expect(css).toContain('--orbit-density-row-height: var(--orbit-layout-row-default)')
    expect(css).toContain('--orbit-density-row-height: var(--orbit-layout-row-comfortable)')
    expect(css).toContain('--orbit-density-card-padding: var(--orbit-layout-card-padding-compact)')
  })

  it('succeeds on the committed generated files', () => {
    const output = runVerify([])
    expect(output).toContain('Token synchronization OK')
    expect(readFileSync(tsPath, 'utf8')).toContain('export const BREAKPOINTS')
  })

  it('fails explicitly when a token is missing from tokens.json', () => {
    const dir = tempWorkspace()
    const altered = JSON.parse(source) as {
      orbit: {
        color: { semantic: { text: Record<string, unknown> } }
        layout: { header: { height: string } }
      }
    }
    delete altered.orbit.color.semantic.text.primary
    const alteredPath = join(dir, 'tokens.json')
    writeFileSync(alteredPath, JSON.stringify(altered))
    const output = runVerify(['--tokens', alteredPath])
    expect(output).toContain('Token synchronization failed')
    expect(output).toContain('unknown token --orbit-color-text-primary')
  })

  it('fails when a CSS variable value is altered', () => {
    const dir = tempWorkspace()
    const alteredCss = css.replace(
      '--orbit-color-action-focus-ring: var(--orbit-color-accent-400)',
      '--orbit-color-action-focus-ring: var(--orbit-color-accent-500)',
    )
    const alteredPath = join(dir, 'tokens.css')
    writeFileSync(alteredPath, alteredCss)
    const output = runVerify(['--css', alteredPath])
    expect(output).toContain('altered token --orbit-color-action-focus-ring')
  })

  it('fails when tokens.json is altered without regeneration (build gate)', () => {
    const dir = tempWorkspace()
    const altered = JSON.parse(source) as {
      orbit: { layout: { header: { height: string } } }
    }
    altered.orbit.layout.header.height = '64px'
    const alteredPath = join(dir, 'tokens.json')
    writeFileSync(alteredPath, JSON.stringify(altered))
    const output = runVerify(['--tokens', alteredPath])
    expect(output).toContain('altered token --orbit-layout-header-height')
    const packageJson = JSON.parse(readFileSync(resolve(uiRoot, 'package.json'), 'utf8'))
    expect(packageJson.scripts.build).toContain('verify-tokens.mjs')
  })

  it('flags a hard-coded colour in shell sources (V-01)', () => {
    const dir = tempWorkspace()
    writeFileSync(join(dir, 'bad.vue'), '<style>.x { color: #fff; }</style>')
    const output = runVerify(['--root', dir])
    expect(output).toContain('hard-coded colour')
  })
})
