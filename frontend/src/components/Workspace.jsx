/* Shared pieces for the legal workspace: matter pickers, source pickers, redlines and status badges. */
import { useEffect, useMemo, useState } from 'react'
import { ClipboardPaste, FileText, PenLine, X } from 'lucide-react'
import { api } from '../lib/api'
import { Field } from './ui'

/** Cases and clients of the practice, loaded once per page. */
export function useMatters() {
  const [m, setM] = useState({ cases: [], clients: [], loading: true })
  useEffect(() => {
    let alive = true
    Promise.all([api('/cases').catch(() => []), api('/clients').catch(() => [])])
      .then(([cases, clients]) => { if (alive) setM({ cases, clients, loading: false }) })
    return () => { alive = false }
  }, [])
  return m
}

/** Case (and, without a case, client) selector. value = { case_id, client_id } */
export function MatterPicker({ value, onChange, matters, allowClient = true, caseLabel = 'Case', optional = true }) {
  const { cases, clients } = matters
  return (
    <div className={allowClient && !value.case_id ? 'grid-2' : ''}>
      <Field label={caseLabel} hint={optional ? 'Facts from the case and its documents are used automatically.' : undefined}>
        <select className="select" value={value.case_id || ''} onChange={(e) => onChange({ case_id: e.target.value || null, client_id: null })}>
          <option value="">{optional ? 'No case' : 'Choose a case'}</option>
          {cases.map((c) => <option key={c.id} value={c.id}>{c.title}{c.client?.name ? ` - ${c.client.name}` : ''}</option>)}
        </select>
      </Field>
      {allowClient && !value.case_id && (
        <Field label="Client">
          <select className="select" value={value.client_id || ''} onChange={(e) => onChange({ case_id: null, client_id: e.target.value || null })}>
            <option value="">No client</option>
            {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
      )}
    </div>
  )
}

/** Ready documents and drafts that can be analysed. */
export function useSourceOptions(caseId) {
  const [opts, setOpts] = useState({ documents: [], drafts: [], loading: true })
  useEffect(() => {
    let alive = true
    setOpts((o) => ({ ...o, loading: true }))
    Promise.all([
      api('/documents', { query: { case_id: caseId || undefined } }).catch(() => []),
      api('/drafts', { query: { case_id: caseId || undefined } }).catch(() => []),
    ]).then(([documents, drafts]) => {
      if (!alive) return
      setOpts({
        documents: documents.filter((d) => d.status === 'ready'),
        drafts: drafts.filter((d) => d.status !== 'generating' && d.status !== 'failed'),
        loading: false,
      })
    })
    return () => { alive = false }
  }, [caseId])
  return opts
}

export const sourceKey = (s) => (s.type === 'text' ? `text:${s.name}` : `${s.type}:${s.id}`)

/**
 * Pick sources: documents, drafts or pasted text.
 * value: [{ type, id?, name, text? }]
 */
export function SourcePicker({ value, onChange, options, max = 1, label = 'Document', allowText = true }) {
  const [mode, setMode] = useState('document')
  const [pasted, setPasted] = useState({ name: '', text: '' })
  const chosen = useMemo(() => new Set(value.map(sourceKey)), [value])
  const full = value.length >= max
  const add = (s) => {
    if (chosen.has(sourceKey(s))) return
    onChange(max === 1 ? [s] : [...value, s].slice(0, max))
  }
  const remove = (k) => onChange(value.filter((s) => sourceKey(s) !== k))
  return (
    <div className="col gap-8">
      <div className="row between wrap">
        <span className="label">{label}{max > 1 ? ` (up to ${max})` : ''}</span>
        <div className="segmented">
          <button type="button" className={mode === 'document' ? 'on' : ''} onClick={() => setMode('document')}>Documents</button>
          <button type="button" className={mode === 'draft' ? 'on' : ''} onClick={() => setMode('draft')}>Drafts</button>
          {allowText && <button type="button" className={mode === 'text' ? 'on' : ''} onClick={() => setMode('text')}>Paste text</button>}
        </div>
      </div>
      {value.length > 0 && (
        <div className="chips">
          {value.map((s) => (
            <span key={sourceKey(s)} className="chip on">
              {s.type === 'draft' ? <PenLine size={13} /> : s.type === 'text' ? <ClipboardPaste size={13} /> : <FileText size={13} />}
              <span className="ellipsis" style={{ maxWidth: 260 }}>{s.name}</span>
              <button type="button" className="chip-x" onClick={() => remove(sourceKey(s))} aria-label={`Remove ${s.name}`}><X size={12} /></button>
            </span>
          ))}
        </div>
      )}
      {!full || max === 1 ? (
        mode === 'text' ? (
          <div className="col gap-8">
            <input className="input" placeholder="Name (e.g. Counterparty draft)" value={pasted.name} onChange={(e) => setPasted({ ...pasted, name: e.target.value })} />
            <textarea className="textarea" rows={6} placeholder="Paste the text here" value={pasted.text} onChange={(e) => setPasted({ ...pasted, text: e.target.value })} />
            <div><button type="button" className="btn btn-sm" disabled={pasted.text.trim().length < 20}
              onClick={() => { add({ type: 'text', name: pasted.name.trim() || 'Pasted text', text: pasted.text }); setPasted({ name: '', text: '' }) }}>Use this text</button></div>
          </div>
        ) : (
          <div className="pick-list">
            {options.loading && <div className="small muted" style={{ padding: 12 }}><span className="spinner" /></div>}
            {!options.loading && (mode === 'document' ? options.documents : options.drafts).length === 0 && (
              <div className="small muted" style={{ padding: 12 }}>
                {mode === 'document' ? 'No readable documents here yet. Upload them to the case first.' : 'No drafts here yet.'}
              </div>
            )}
            {(mode === 'document' ? options.documents : options.drafts).map((d) => {
              const s = mode === 'document'
                ? { type: 'document', id: d.id, name: d.name }
                : { type: 'draft', id: d.id, name: `${d.title} (v${d.version})` }
              const on = chosen.has(sourceKey(s))
              return (
                <button type="button" key={d.id} className={`pick ${on ? 'on' : ''}`} onClick={() => (on ? remove(sourceKey(s)) : add(s))}>
                  {mode === 'document' ? <FileText size={15} /> : <PenLine size={15} />}
                  <span className="grow ellipsis">{s.name}</span>
                  <span className="tiny muted ellipsis" style={{ maxWidth: 200 }}>{mode === 'document' ? (d.doc_type_label || d.case_title || '') : (d.case_title || d.status_label)}</span>
                </button>
              )
            })}
          </div>
        )
      ) : null}
    </div>
  )
}

/** Word-level redline. segments: [{ op: 'eq' | 'ins' | 'del', text }] */
export function Redline({ segments }) {
  return (
    <span className="redline">
      {segments.map((s, i) => (
        s.op === 'ins' ? <ins key={i}>{s.text}</ins> : s.op === 'del' ? <del key={i}>{s.text}</del> : <span key={i}>{s.text}</span>
      ))}
    </span>
  )
}

const RISK = { high: 'High risk', medium: 'Medium risk', low: 'Low risk', ok: 'In line' }
export function RiskBadge({ risk }) {
  return <span className={`badge risk-${risk}`}>{RISK[risk] || risk}</span>
}

export function StatusPill({ status, label }) {
  const busy = status === 'generating' || status === 'processing'
  return <span className={`badge ${status === 'failed' ? 'badge-solid' : ''}`}>{busy && <span className="spinner" style={{ width: 10, height: 10 }} />}{label}</span>
}

/** Highlight the [● blank] markers left for missing facts. */
export function withBlanks(text) {
  const parts = (text || '').split(/(\[●[^\]]*\])/g)
  return parts.map((p, i) => (p.startsWith('[●') ? <mark key={i} className="blank">{p}</mark> : p))
}
