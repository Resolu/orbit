/**
 * Minimal SemVer 2.0.0 comparison (13-02).
 *
 * The desktop client checks the Core version it discovers through
 * `GET /api/core/version` against the compatibility range compiled into the
 * client (arch. 18, DEC-P10). No dependency is added for this: the subset
 * needed is precedence comparison, including the prerelease rules.
 */

export interface SemVer {
  major: number
  minor: number
  patch: number
  /** Dot-separated prerelease identifiers (`[]` for a release). */
  prerelease: readonly string[]
}

const PATTERN =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?$/

/** Parse a strict SemVer 2.0.0 string; build metadata is ignored. */
export function parseSemVer(value: string): SemVer | null {
  const match = PATTERN.exec(value.trim())
  if (match === null) return null
  return {
    major: Number(match[1]),
    minor: Number(match[2]),
    patch: Number(match[3]),
    prerelease: match[4] === undefined ? [] : match[4].split('.'),
  }
}

function compareIdentifiers(a: string, b: string): number {
  const aNumeric = /^\d+$/.test(a)
  const bNumeric = /^\d+$/.test(b)
  if (aNumeric && bNumeric) return Number(a) - Number(b)
  if (aNumeric) return -1 // numeric identifiers have lower precedence
  if (bNumeric) return 1
  return a < b ? -1 : a > b ? 1 : 0
}

/** Negative, zero or positive precedence of `a` relative to `b`. */
export function compareSemVer(a: SemVer, b: SemVer): number {
  if (a.major !== b.major) return a.major - b.major
  if (a.minor !== b.minor) return a.minor - b.minor
  if (a.patch !== b.patch) return a.patch - b.patch
  // A release has higher precedence than any of its prereleases.
  if (a.prerelease.length === 0 && b.prerelease.length === 0) return 0
  if (a.prerelease.length === 0) return 1
  if (b.prerelease.length === 0) return -1
  const length = Math.min(a.prerelease.length, b.prerelease.length)
  for (let index = 0; index < length; index += 1) {
    const left = a.prerelease[index] as string
    const right = b.prerelease[index] as string
    const order = compareIdentifiers(left, right)
    if (order !== 0) return order
  }
  return a.prerelease.length - b.prerelease.length
}

/** String-level comparison; `null` when either side is not valid SemVer. */
export function compareVersionStrings(a: string, b: string): number | null {
  const left = parseSemVer(a)
  const right = parseSemVer(b)
  if (left === null || right === null) return null
  return compareSemVer(left, right)
}

/**
 * Whether `version` is in `[min, maxExclusive)`.
 * Returns `null` when a value cannot be parsed (unknown compatibility).
 */
export function isVersionInRange(
  version: string,
  min: string,
  maxExclusive: string,
): boolean | null {
  const lower = compareVersionStrings(version, min)
  const upper = compareVersionStrings(version, maxExclusive)
  if (lower === null || upper === null) return null
  return lower >= 0 && upper < 0
}
