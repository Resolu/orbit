/**
 * UI-side defense-in-depth masking for secret-looking fields (SEC-004 / CUI-1203).
 *
 * The Core LoggingSystem already masks secrets at write time (01-05). This
 * module prevents accidental rendering if a sensitive field reaches the UI
 * (e.g. future plugin-provided structured field). It never "reveals" a value.
 */

const SENSITIVE_KEY =
  /(^|[_\-.])(password|passwd|secret|token|api[_-]?key|apikey|authorization|cookie|session|credential|private[_-]?key|client[_-]?secret|access[_-]?key)($|[_\-.])/i

const SENSITIVE_VALUE =
  /^(Bearer\s+[A-Za-z0-9\-._~+/]+=*|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{16,})/

export const MASKED_VALUE = '••••'
export const MASKED_NOTICE = 'masked — value not logged'

export function isSensitiveKey(key: string): boolean {
  return SENSITIVE_KEY.test(key)
}

export function isSensitiveValue(value: unknown): boolean {
  return typeof value === 'string' && SENSITIVE_VALUE.test(value.trim())
}

export function maskValue(key: string | null, value: unknown): { value: unknown; masked: boolean } {
  if (key !== null && isSensitiveKey(key)) return { value: MASKED_VALUE, masked: true }
  if (isSensitiveValue(value)) return { value: MASKED_VALUE, masked: true }
  if (value !== null && typeof value === 'object') {
    if (Array.isArray(value)) {
      let masked = false
      const items = value.map((item) => {
        const r = maskValue(null, item)
        masked = masked || r.masked
        return r.value
      })
      return { value: items, masked }
    }
    const out: Record<string, unknown> = {}
    let masked = false
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      const r = maskValue(k, v)
      masked = masked || r.masked
      out[k] = r.value
    }
    return { value: out, masked }
  }
  return { value, masked: false }
}

export function maskText(message: string): string {
  // Conservative: mask obvious tokens and sensitive key=value pairs in free text.
  return message
    .replace(/Bearer\s+[A-Za-z0-9\-._~+/]+=*/g, `Bearer ${MASKED_VALUE}`)
    .replace(/\b(sk-[A-Za-z0-9]{8,})\b/g, MASKED_VALUE)
    .replace(/\b(ghp_[A-Za-z0-9]{8,})\b/g, MASKED_VALUE)
    .replace(
      /\b(password|passwd|secret|token|api[_-]?key|apikey|authorization|cookie|session|credential|client_secret|access_key)\s*[:=]\s*([^\s,;]+)/gi,
      (_m, key: string) => `${key}=${MASKED_VALUE}`,
    )
}

export function maskFields(fields: Record<string, unknown>): {
  fields: Record<string, unknown>
  maskedKeys: string[]
} {
  const out: Record<string, unknown> = {}
  const maskedKeys: string[] = []
  for (const [key, value] of Object.entries(fields)) {
    const r = maskValue(key, value)
    out[key] = r.value
    if (r.masked) maskedKeys.push(key)
  }
  return { fields: out, maskedKeys }
}
