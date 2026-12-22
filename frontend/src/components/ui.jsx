import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertCircle, Check, Inbox, Scale, X } from 'lucide-react'

/* ---------------------------------------------------------------- brand */
export function Logo({ to, compact = false }) {
  return (
    <span className="brand">
      <span className="brand-mark"><Scale /></span>
      {!compact && <span>Legal AI</span>}
    </span>
  )
}

/* ---------------------------------------------------------------- toasts */
const ToastContext = createContext(() => {})
export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((message, { error = false, ms = 3200 } = {}) => {
    const id = Math.random().toString(36).slice(2)
    setItems((xs) => [...xs.slice(-1), { id, message, error }])
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), ms)
  }, [])
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={t.error ? 'toast error' : 'toast'}>{t.error ? <AlertCircle /> : <Check />}<span>{t.message}</span></div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
export const useToast = () => useContext(ToastContext)

/* ---------------------------------------------------------------- overlays */
export function Modal({ title, onClose, children, footer, wide = false }) {
  const dialog = useRef(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const previous = document.activeElement
    const node = dialog.current
    const focusable = () => Array.from(node.querySelectorAll(
      'button:enabled, a[href], input:enabled, select:enabled, textarea:enabled, [tabindex="0"]',
    )).filter((el) => el.getClientRects().length)
    node.focus()
    const onKey = (e) => {
      if (node !== Array.from(document.querySelectorAll('.modal[role="dialog"]')).at(-1)) return
      if (e.key === 'Escape') close.current?.()
      if (e.key !== 'Tab') return
      const fields = focusable()
      const first = fields[0] || node
      const last = fields.at(-1) || node
      if (!fields.includes(document.activeElement) || document.activeElement === (e.shiftKey ? first : last)) {
        e.preventDefault()
        const next = e.shiftKey ? last : first
        next.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
      previous?.focus({ preventScroll: true })
    }
  }, [])
  return createPortal(
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.() }}>
      <div className={`modal ${wide ? 'wide' : ''}`} ref={dialog} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="btn btn-ghost btn-icon btn-sm" onClick={onClose} disabled={!onClose} aria-label="Close"><X /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  )
}

export function Confirm({ title, message, confirmLabel = 'Confirm', onConfirm, onClose, danger = false }) {
  const [busy, setBusy] = useState(false)
  return (
    <Modal title={title} onClose={onClose} footer={(
      <>
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} disabled={busy}
          onClick={async () => { setBusy(true); try { await onConfirm() } finally { setBusy(false) } }}>
          {busy && <span className="spinner" />}{confirmLabel}
        </button>
      </>
    )}>
      <p className="muted">{message}</p>
    </Modal>
  )
}

export function Popover({ open, onClose, children, className = '', style }) {
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose() }
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    const timer = setTimeout(() => document.addEventListener('mousedown', onDown), 0)
    document.addEventListener('keydown', onKey)
    return () => { clearTimeout(timer); document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open, onClose])
  if (!open) return null
  return <div ref={ref} className={`menu ${className}`} style={style}>{children}</div>
}

/* ---------------------------------------------------------------- bits */
export function Avatar({ name, initials, size = '', online, ink = false }) {
  const text = initials || (name || '?').split(/\s+/).filter((p) => !/^adv\.?$/i.test(p)).map((p) => p[0]).slice(0, 2).join('').toUpperCase()
  return (
    <span className={`avatar ${size} ${ink ? 'ink' : ''}`} aria-hidden="true">
      {text}
      {online !== undefined && <span className={`presence ${online ? 'on' : ''}`} />}
    </span>
  )
}

export function Spinner({ label }) {
  return <span className="row muted small"><span className="spinner" />{label}</span>
}

export function PageLoader() {
  return (
    <div className="col gap-12" aria-busy="true">
      <div className="skeleton" style={{ height: 28, width: 220 }} />
      <div className="skeleton" style={{ height: 16, width: 320, maxWidth: '100%' }} />
      <div className="grid-3 mt-16">
        {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 110 }} />)}
      </div>
      <div className="skeleton mt-16" style={{ height: 240 }} />
    </div>
  )
}

export function Empty({ icon: Icon = Inbox, title, children, action }) {
  return (
    <div className="empty">
      <Icon />
      {title && <h4>{title}</h4>}
      {children && <p className="small">{children}</p>}
      {action && <div className="mt-16">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="empty">
      <AlertCircle />
      <h4>Couldn't load this</h4>
      <p className="small">{error?.message || 'Please try again.'}</p>
      {onRetry && <button className="btn btn-sm mt-12" onClick={onRetry}>Try again</button>}
    </div>
  )
}

export function Field({ label, hint, error, children }) {
  return (
    <label className="field">
      {label && <span>{label}</span>}
      {children}
      {error ? <span className="error-text">{error}</span> : hint ? <span className="hint">{hint}</span> : null}
    </label>
  )
}

export function Switch({ checked, onChange, label, disabled }) {
  return (
    <label className="switch" aria-label={label}>
      <input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="track" />
    </label>
  )
}

export function Segmented({ value, options, onChange }) {
  return (
    <div className="segmented" role="tablist">
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" aria-selected={value === o.value}
          className={value === o.value ? 'on' : ''} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  )
}

export function Tabs({ value, tabs, onChange }) {
  const strip = useRef(null)
  useEffect(() => {
    const box = strip.current
    const active = box?.querySelector('[aria-selected="true"]')
    if (!active) return
    const reveal = () => {
      if (box.scrollWidth <= box.clientWidth) return
      const bounds = box.getBoundingClientRect()
      const tab = active.getBoundingClientRect()
      if (tab.right > bounds.right || tab.left < bounds.left) {
        box.scrollLeft += tab.left - bounds.left - (box.clientWidth - tab.width) / 2
      }
    }
    reveal()
    window.addEventListener('resize', reveal)
    return () => window.removeEventListener('resize', reveal)
  }, [value])
  return (
    <div ref={strip} className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} className={value === t.value ? 'on' : ''}
          onClick={() => onChange(t.value)}>
          {t.label}{t.count ? <span className="count">{t.count}</span> : null}
        </button>
      ))}
    </div>
  )
}

export function ProgressBar({ value }) {
  return <div className="progress" aria-valuenow={Math.round(value * 100)} role="progressbar"><span style={{ width: `${Math.round(value * 100)}%` }} /></div>
}

export function StageBar({ stages }) {
  return <div className="stage-bar">{stages.map((s) => <span key={s.key} className={s.state} title={s.label} />)}</div>
}

/* Tiny, safe markdown renderer for assistant answers and guides (no raw HTML). */
function inline(text, keyBase) {
  const out = []
  const re = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g
  let last = 0
  let m
  let i = 0
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const t = m[0]
    const k = `${keyBase}-${i++}`
    if (t.startsWith('**')) out.push(<strong key={k}>{t.slice(2, -2)}</strong>)
    else if (t.startsWith('`')) out.push(<code key={k}>{t.slice(1, -1)}</code>)
    else if (t.startsWith('[')) {
      const [, label, href] = t.match(/\[([^\]]+)\]\(([^)\s]+)\)/)
      const safe = /^(https?:\/\/|\/)/.test(href) ? href : '#'
      out.push(<a key={k} className="link" href={safe} target={safe.startsWith('/') ? undefined : '_blank'} rel="noreferrer">{label}</a>)
    } else out.push(<em key={k}>{t.slice(1, -1)}</em>)
    last = m.index + t.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

export function Markdown({ text, compact = false }) {
  const lines = (text || '').replace(/\r/g, '').split('\n')
  const blocks = []
  let list = null
  let para = []
  const flushPara = () => { if (para.length) { blocks.push({ t: 'p', text: para.join(' ') }); para = [] } }
  const flushList = () => { if (list) { blocks.push(list); list = null } }
  for (const raw of lines) {
    const line = raw.trimEnd()
    const h = line.match(/^(#{1,4})\s+(.*)/)
    const ul = line.match(/^\s*[-*•]\s+(.*)/)
    const ol = line.match(/^\s*(\d+)[.)]\s+(.*)/)
    if (!line.trim()) { flushPara(); flushList(); continue }
    if (h) { flushPara(); flushList(); blocks.push({ t: h[1].length <= 2 ? 'h2' : 'h3', text: h[2] }); continue }
    if (ul || ol) {
      flushPara()
      const kind = ul ? 'ul' : 'ol'
      if (!list || list.t !== kind) { flushList(); list = { t: kind, items: [] } }
      list.items.push(ul ? ul[1] : ol[2])
      continue
    }
    flushList()
    para.push(line.trim())
  }
  flushPara(); flushList()
  return (
    <div className={`prose ${compact ? 'compact' : ''}`}>
      {blocks.map((b, i) => {
        if (b.t === 'h2') return <h2 key={i}>{inline(b.text, i)}</h2>
        if (b.t === 'h3') return <h3 key={i}>{inline(b.text, i)}</h3>
        if (b.t === 'ul') return <ul key={i}>{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</ul>
        if (b.t === 'ol') return <ol key={i}>{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</ol>
        return <p key={i}>{inline(b.text, i)}</p>
      })}
    </div>
  )
}
