export class ApiError extends Error {
  constructor(status, message, hint) { super(message); this.status = status; this.hint = hint }
}

export async function api(path, { method = 'GET', body } = {}) {
  const r = await fetch(path, {
    method, credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) {
    const d = j.detail
    const msg = typeof d === 'string' ? d : (d && d.error) || j.error || r.statusText
    const hint = (d && d.hint) || j.hint
    throw new ApiError(r.status, msg, hint)
  }
  return j
}

export const get = (p) => api(p)
export const post = (p, body) => api(p, { method: 'POST', body: body || {} })
export const patch = (p, body) => api(p, { method: 'PATCH', body })
export const del = (p) => api(p, { method: 'DELETE' })
