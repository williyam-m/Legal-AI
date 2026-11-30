// Live updates over one WebSocket per tab. The access token is sent in the first frame, never in the URL.
import { useEffect, useRef } from 'react'
import { getToken, refreshSession } from './api'

class Realtime {
  constructor() {
    this.listeners = new Map()
    this.ws = null
    this.closed = true
    this.retry = 0
    this.pingTimer = null
    this.connected = false
  }

  start() {
    if (!this.closed) return
    this.closed = false
    this.connect()
  }

  stop() {
    this.closed = true
    clearInterval(this.pingTimer)
    const ws = this.ws
    this.ws = null
    this.connected = false
    if (ws) ws.close()
  }

  connect() {
    if (this.closed || this.ws) return
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${window.location.host}/api/ws`)
    this.ws = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: getToken() }))
    ws.onmessage = (e) => {
      let msg
      try { msg = JSON.parse(e.data) } catch { return }
      if (msg.type === 'ready') {
        this.retry = 0
        this.connected = true
        clearInterval(this.pingTimer)
        this.pingTimer = setInterval(() => this.send({ type: 'ping' }), 25000)
      }
      this.emit(msg.type, msg.data)
    }
    ws.onclose = async (e) => {
      clearInterval(this.pingTimer)
      if (this.ws !== ws) return
      this.ws = null
      const was = this.connected
      this.connected = false
      if (was) this.emit('_disconnected')
      if (this.closed) return
      if (e.code === 4401) await refreshSession()
      const delay = Math.min(15000, 600 * 2 ** this.retry++)
      setTimeout(() => this.connect(), delay)
    }
  }

  send(obj) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj))
      return true
    }
    return false
  }

  on(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set())
    this.listeners.get(type).add(fn)
    return () => this.listeners.get(type)?.delete(fn)
  }

  emit(type, data) {
    for (const fn of this.listeners.get(type) || []) {
      try { fn(data) } catch (err) { console.error(err) }
    }
  }
}

export const rt = new Realtime()

/** Subscribe to a live event for the lifetime of the component. */
export function useEvent(type, handler) {
  const ref = useRef(handler)
  ref.current = handler
  useEffect(() => rt.on(type, (data) => ref.current(data)), [type])
}
