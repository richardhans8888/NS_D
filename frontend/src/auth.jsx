import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { get, post } from './api'

const Ctx = createContext(null)
export const useAuth = () => useContext(Ctx)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined)   // undefined = loading, null = signed out
  const [system, setSystem] = useState(null)

  const refreshSystem = useCallback(() => get('/api/system').then(setSystem).catch(() => {}), [])
  useEffect(() => {
    get('/api/auth/me').then(setUser).catch(() => setUser(null))
    refreshSystem()
    const t = setInterval(refreshSystem, 20000)
    return () => clearInterval(t)
  }, [refreshSystem])

  const login = async (email, password) => setUser(await post('/api/auth/login', { email, password }))
  const signup = async (data) => setUser(await post('/api/auth/signup', data))
  const logout = async () => { await post('/api/auth/logout'); setUser(null) }

  return <Ctx.Provider value={{ user, system, login, signup, logout, refreshSystem }}>{children}</Ctx.Provider>
}
