import { createContext, useCallback, useContext, useState } from 'react'

const Ctx = createContext(() => {})
export const useToast = () => useContext(Ctx)

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((msg, opts = {}) => {
    const id = Math.random().toString(36).slice(2)
    setItems((x) => [...x, { id, msg, err: opts.error }])
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), opts.ms || (opts.error ? 7000 : 3000))
  }, [])
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="toasts">{items.map((t) => <div key={t.id} className={'toast' + (t.err ? ' err' : '')}>{t.msg}</div>)}</div>
    </Ctx.Provider>
  )
}
