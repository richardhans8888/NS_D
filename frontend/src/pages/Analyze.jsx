import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { get, post } from '../api'

/** "Analyze" in the sidebar: reopen the most recent project, or start a fresh one. */
export default function Analyze() {
  const nav = useNavigate()
  useEffect(() => {
    get('/api/projects').then(async (ps) => {
      const p = ps[0] || (await post('/api/projects', { name: 'Untitled project' }))
      nav(`/analyze/${p.id}`, { replace: true })
    })
  }, [nav])
  return null
}
