import { describe, expect, it } from 'vitest'

import {
  compareSemVer,
  compareVersionStrings,
  isVersionInRange,
  parseSemVer,
} from '@/services/semver'

describe('SemVer 2.0.0 (13-02)', () => {
  it('parses valid versions and rejects malformed ones', () => {
    expect(parseSemVer('1.2.3')).toEqual({ major: 1, minor: 2, patch: 3, prerelease: [] })
    expect(parseSemVer('1.2.3-alpha.1+build.5')?.prerelease).toEqual(['alpha', '1'])
    expect(parseSemVer('01.2.3')).toBeNull()
    expect(parseSemVer('1.2')).toBeNull()
    expect(parseSemVer('v1.2.3')).toBeNull()
  })

  it('follows the specification precedence rules', () => {
    const ordered = ['1.0.0-alpha', '1.0.0-alpha.1', '1.0.0-beta', '1.0.0', '1.0.1', '1.1.0', '2.0.0']
    for (let index = 1; index < ordered.length; index += 1) {
      const previous = ordered[index - 1] as string
      const current = ordered[index] as string
      expect(compareVersionStrings(previous, current)).toBeLessThan(0)
      expect(compareVersionStrings(current, previous)).toBeGreaterThan(0)
    }
    expect(compareVersionStrings('1.0.0', '1.0.0')).toBe(0)
  })

  it('compares numeric prerelease identifiers numerically', () => {
    const left = parseSemVer('1.0.0-2')
    const right = parseSemVer('1.0.0-10')
    expect(left && right && compareSemVer(left, right)).toBeLessThan(0)
  })

  it('checks a half-open compatibility range', () => {
    expect(isVersionInRange('0.5.0', '0.1.0', '1.0.0')).toBe(true)
    expect(isVersionInRange('0.1.0', '0.1.0', '1.0.0')).toBe(true)
    expect(isVersionInRange('1.0.0', '0.1.0', '1.0.0')).toBe(false)
    expect(isVersionInRange('0.0.9', '0.1.0', '1.0.0')).toBe(false)
    expect(isVersionInRange('not-a-version', '0.1.0', '1.0.0')).toBeNull()
  })
})
