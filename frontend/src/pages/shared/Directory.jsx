import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Search, SearchX } from 'lucide-react'
import LawyerCard from '../../components/LawyerCard'
import { LocationButton } from '../../components/LocationPicker'
import { Empty, ErrorState, Field } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { useApi, useCatalog, useDebounced } from '../../lib/hooks'

const SORTS = [
  ['relevance', 'Best match'], ['rating', 'Highest rated'], ['experience', 'Most experienced'], ['fee_low', 'Lowest fee'],
]

/** Lawyer directory. Defaults to Tamil Nadu → Chennai (or the signed-in client's own district). */
export default function Directory({ basePath = '/lawyers', embedded = false }) {
  const { user } = useAuth()
  const catalog = useCatalog()
  const [params, setParams] = useSearchParams()
  const state = params.get('state') ?? (user?.role === 'client' && user.state ? user.state : 'Tamil Nadu')
  const district = params.get('district') ?? (user?.role === 'client' && user.district ? user.district : 'Chennai')
  const area = params.get('area') || ''
  const language = params.get('language') || ''
  const sort = params.get('sort') || 'relevance'
  const [q, setQ] = useState(params.get('q') || '')
  const dq = useDebounced(q, 350)
  const [page, setPage] = useState(1)

  const update = (patch) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v === '' || v == null) next.delete(k); else next.set(k, v) }
    if ('state' in patch && !patch.district) next.set('district', '')
    setParams(next, { replace: true })
    setPage(1)
  }
  useEffect(() => { if ((params.get('q') || '') !== dq) update({ q: dq }) }, [dq]) // eslint-disable-line react-hooks/exhaustive-deps

  const { data, error, loading, reload } = useApi('/lawyers', {
    query: { state, district: district || undefined, practice_area: area, language, q: dq, sort, page, page_size: 12 },
  })
  const scopeNote = data && data.scope !== 'district' && district
    ? (data.scope === 'state' ? `No lawyers listed in ${district} yet for this search - showing others in ${state}.` : `No lawyers in ${state} match yet - showing lawyers across India.`)
    : null

  return (
    <div className={embedded ? '' : 'container'} style={embedded ? undefined : { padding: '40px 0 80px' }}>
      {!embedded && (
        <div className="page-head">
          <div>
            <h1 style={{ fontSize: 34 }}>Find a lawyer</h1>
            <p>Advocates practising in your area, for your kind of matter.</p>
          </div>
        </div>
      )}
      <div className="filters">
        <div className="field" style={{ flex: '0 0 auto' }}>
          <span>Location</span>
          <LocationButton state={state} district={district} onChange={(v) => update({ state: v.state, district: v.district || '' })} />
        </div>
        <Field label="Search">
          <div className="input-icon"><Search /><input className="input" placeholder="Name, court or keyword" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        </Field>
        <Field label="Area of law">
          <select className="select" value={area} onChange={(e) => update({ area: e.target.value })}>
            <option value="">All areas</option>
            {catalog?.practice_areas.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </Field>
        <Field label="Language">
          <select className="select" value={language} onChange={(e) => update({ language: e.target.value })}>
            <option value="">Any language</option>
            {catalog?.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </Field>
        <Field label="Sort by">
          <select className="select" value={sort} onChange={(e) => update({ sort: e.target.value })}>
            {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
      </div>

      {scopeNote && <div className="notice mb-16">{scopeNote}</div>}
      {error ? <ErrorState error={error} onRetry={reload} />
        : loading && !data ? <div className="grid-3">{Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton" style={{ height: 280 }} />)}</div>
          : data.items.length === 0 ? (
            <Empty icon={SearchX} title="No lawyers found">Try a different area of law, or widen your search to the whole state.</Empty>
          ) : (
            <>
              <p className="small muted mb-16">{data.total} lawyer{data.total === 1 ? '' : 's'}{data.scope === 'district' && district ? ` in ${district}, ${state}` : data.scope === 'state' ? ` in ${state}` : ' in India'}</p>
              <div className="grid-3" style={{ opacity: loading ? 0.6 : 1, transition: 'opacity 0.2s' }}>
                {data.items.map((l) => <LawyerCard key={l.id} lawyer={l} to={`${basePath}/${l.slug}`} />)}
              </div>
              {data.total > data.page_size && (
                <div className="row mt-24" style={{ justifyContent: 'center' }}>
                  <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                  <span className="small muted">Page {page} of {Math.ceil(data.total / data.page_size)}</span>
                  <button className="btn btn-sm" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button>
                </div>
              )}
            </>
          )}
    </div>
  )
}
