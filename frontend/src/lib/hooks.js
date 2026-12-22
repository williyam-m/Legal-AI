import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

/** Load data from the API; `reload()` refetches, `setData` allows optimistic updates. */
export function useApi(path, { query, body, enabled = true, deps = [] } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(Boolean(enabled && path))
  const key = JSON.stringify([path, query, body, enabled, ...deps])
  const request = useRef(null)
  const activeKey = useRef(key)

  const load = useCallback(async ({ quiet = false } = {}) => {
    if (key !== activeKey.current) return null
    request.current?.abort()
    if (!enabled || !path) { setLoading(false); return null }
    const controller = new AbortController()
    request.current = controller
    if (!quiet) setLoading(true)
    try {
      const result = await api(path, { query, body, method: body ? 'POST' : 'GET', signal: controller.signal })
      if (controller.signal.aborted) return null
      setData(result)
      setError(null)
      return result
    } catch (e) {
      if (!controller.signal.aborted) setError(e)
      return null
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    activeKey.current = key
    load()
    return () => { activeKey.current = null; request.current?.abort() }
  }, [key, load])
  return { data, error, loading, reload: (opts) => load({ quiet: true, ...opts }), setData }
}

let catalogCache = null
let catalogPromise = null
export function useCatalog() {
  const [catalog, setCatalog] = useState(catalogCache)
  useEffect(() => {
    if (catalogCache) return
    catalogPromise = catalogPromise || api('/reference/catalog').then((c) => { catalogCache = c; return c })
    catalogPromise.then(setCatalog).catch(() => { catalogPromise = null })
  }, [])
  return catalog
}

let statesCache = null
export function useStates() {
  const [states, setStates] = useState(statesCache)
  useEffect(() => {
    if (statesCache) return
    api('/reference/states').then((s) => { statesCache = s; setStates(s) }).catch(() => {})
  }, [])
  return states
}

const districtCache = {}
export function useDistricts(state) {
  const [districts, setDistricts] = useState(state ? districtCache[state] : null)
  useEffect(() => {
    if (!state) { setDistricts(null); return }
    if (districtCache[state]) { setDistricts(districtCache[state]); return }
    api(`/reference/states/${encodeURIComponent(state)}/districts`)
      .then((d) => { districtCache[state] = d.districts; setDistricts(d.districts) })
      .catch(() => setDistricts([]))
  }, [state])
  return districts
}

export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

export function useLocalState(key, initial) {
  const [value, setValue] = useState(() => {
    try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : initial } catch { return initial }
  })
  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* private mode */ } }, [key, value])
  return [value, setValue]
}

/** Adds `.in` to `.reveal` elements as they scroll into view. */
export function useReveal(deps = []) {
  useEffect(() => {
    const els = document.querySelectorAll('.reveal:not(.in)')
    if (!('IntersectionObserver' in window)) { els.forEach((el) => el.classList.add('in')); return undefined }
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) }
    }, { threshold: 0.12, rootMargin: '0px 0px -8% 0px' })
    els.forEach((el) => io.observe(el))
    return () => io.disconnect()
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
}

export function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.getAttribute('data-theme') || 'light')
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0a0a0a' : '#ffffff')
    try { localStorage.setItem('legalai.theme', theme) } catch { /* ignore */ }
  }, [theme])
  return [theme, () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))]
}
