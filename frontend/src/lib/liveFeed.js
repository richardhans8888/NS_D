import { get } from '../api'

/* Live disaster feed in two steps: the server answers at once with its latest snapshot; when that snapshot is
   being refreshed ("pending"), a second request waits for the fresh one. onData is called for each answer. */
export async function loadLive(region, { refresh = false, onData, isCurrent = () => true }) {
  const first = await get(`/api/live?region=${region}${refresh ? '&refresh=1' : ''}`)
  if (!isCurrent()) return
  onData(first)
  if (!first.pending) return
  try {
    const full = await get(`/api/live?region=${region}&complete=1`)
    if (isCurrent()) onData(full)
  } catch { /* keep the snapshot already shown */ }
}
