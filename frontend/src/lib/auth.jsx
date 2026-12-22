import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, getRefreshError, markSession, onSessionExpired, refreshSession, setToken } from './api'
import { rt } from './realtime'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [sessionError, setSessionError] = useState(null)

  useEffect(() => {
    onSessionExpired(() => { setToken(null); setUser(null); markSession(false) })
    refreshSession({ initial: true }).then((s) => {
      if (s) setUser(s.user)
      else setSessionError(getRefreshError())
    }).finally(() => setReady(true))
  }, [])

  // Live connection + proactive token refresh while signed in.
  useEffect(() => {
    if (!user) return undefined
    rt.start()
    const timer = setInterval(() => { refreshSession() }, 12 * 60 * 1000)
    return () => { clearInterval(timer); rt.stop() }
  }, [user?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const start = useCallback((data) => { setToken(data.access_token); markSession(true); setSessionError(null); setUser(data.user); return data.user }, [])

  const value = useMemo(() => ({
    user,
    ready,
    sessionError,
    // Lawyers and support staff share the practice workspace.
    isLawyer: user?.role === 'lawyer' || user?.role === 'staff',
    isStaff: user?.role === 'staff',
    isOwner: user?.member_role === 'owner',
    isClient: user?.role === 'client',
    login: async (email, password) => start(await api('/auth/login', { method: 'POST', body: { email, password } })),
    register: async (payload) => start(await api('/auth/register', { method: 'POST', body: payload })),
    acceptInvite: async (token, password) => start(await api('/auth/accept-invite', { method: 'POST', body: { token, password } })),
    logout: async () => {
      await api('/auth/logout', { method: 'POST' }).catch(() => {})
      markSession(false)
      setToken(null)
      setUser(null)
    },
    refreshUser: async () => setUser(await api('/auth/me')),
    setUser,
  }), [user, ready, sessionError, start])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)
export const isPractice = (user) => user?.role === 'lawyer' || user?.role === 'staff'
export const homeFor = (user) => (isPractice(user) ? '/lawyer' : '/client')
