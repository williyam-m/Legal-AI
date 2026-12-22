import { useState } from 'react'
import { Download } from 'lucide-react'
import { api, downloadFile } from '../lib/api'
import { useApi } from '../lib/hooks'
import { ErrorState, Field, PageLoader, useToast } from './ui'

function Reference({ item, open }) {
  return <button className="record-entry" onClick={() => open(item.id)}>
    <strong>{item.citation} · {item.title}</strong>
    <span className="small muted">{item.jurisdiction} · {item.as_of} · {item.status}</span>
  </button>
}

export function References({ id, open }) {
  const [enabled, setEnabled] = useState(false)
  const { data, loading, error, reload } = useApi(`/library/${id}/references`, { enabled })
  return <details onToggle={e => { if (e.currentTarget.open) setEnabled(true) }}>
    <summary className="link small">Citations and mentions</summary>
    {error ? <ErrorState error={error} onRetry={reload} /> : loading || !data ? <PageLoader /> :
      <div className="col gap-8 mt-12">
        <p className="small muted">Text matches within the library. Read each source to determine how the author treated it.</p>
        {['incoming', 'outgoing'].map(direction => <section key={direction}>
          <b className="small">{direction === 'incoming' ? 'Other texts mentioning this reference' : 'Recognized citations in this text'}</b>
          {data[direction].length ? data[direction].map(item => <Reference key={item.id} item={item} open={open} />) :
            <p className="small muted">No matches found</p>}
        </section>)}
        {data.limited && <p className="small muted">Showing a partial list. Search for the reference in the library to review further results.</p>}
      </div>}
  </details>
}

export function Topics({ search }) {
  const [query, setQuery] = useState('')
  const { data, loading, error, reload } = useApi('/library/topics')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const change = async id => {
    if (busy) return
    setBusy(true)
    try {
      if (id) await api('/library/topics/' + id, { method: 'DELETE' })
      else {
        await api('/library/topics', { method: 'POST', body: { query: query.trim() } })
        setQuery('')
      }
      await reload()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <div className="card card-pad col gap-16">
    <h3>Follow a topic</h3>
    <p className="small muted">Get an in-app notification when your practice adds a matching publication. Save up to 20 searches. Use public keywords and omit client details.</p>
    <form className="col gap-12" onSubmit={e => { e.preventDefault(); change() }}>
      <Field label="Topic keywords"><input className="input" type="search" required minLength={2} maxLength={150}
        placeholder="e.g. commercial tenancy" value={query} onChange={e => setQuery(e.target.value)} /></Field>
      <div><button className="btn btn-primary" disabled={busy || query.trim().length < 2}>Follow topic</button></div>
    </form>
    {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <PageLoader /> :
      data?.map(row => <div className="row between wrap" key={row.id}>
        <button className="link" disabled={!row.query} onClick={() => search(row.query)}>{row.query || 'Unavailable topic'}</button>
        <button className="btn btn-sm" disabled={busy} onClick={() => change(row.id)}>Unfollow</button>
      </div>)}
  </div>
}

export function Compare({ open }) {
  const [fields, setFields] = useState({ query: '', areas: '' })
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const jurisdictions = fields.areas.split('\n').map(s => s.trim()).filter(Boolean)
  const body = { query: fields.query.trim(), jurisdictions }
  const change = patch => { setFields({ ...fields, ...patch }); setResult(null) }
  const run = async download => {
    setBusy(true)
    try {
      if (download) await downloadFile('/library/compare', 'comparison.docx', { download: true }, body)
      else setResult(await api('/library/compare', { method: 'POST', body }))
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <div className="col gap-16">
    <div className="card card-pad col gap-12">
      <h3>Compare jurisdictions</h3>
      <Field label="Issue or keywords"><input className="input" type="search" maxLength={150} value={fields.query}
        onChange={e => change({ query: e.target.value })} disabled={busy} /></Field>
      <Field label="Jurisdictions" hint="Use two to five exact library names, one per line.">
        <textarea className="textarea" value={fields.areas} maxLength={510} rows={3} placeholder={'Tamil Nadu\nKerala'}
          onChange={e => change({ areas: e.target.value })} disabled={busy} />
      </Field>
      <div className="row wrap">
        <button className="btn btn-primary" disabled={busy || body.query.length < 2 || jurisdictions.length < 2 || jurisdictions.length > 5}
          onClick={() => run(false)}>Compare sources</button>
        {result && <button className="btn" disabled={busy} onClick={() => run(true)}><Download />Refresh & export Word</button>}
      </div>
    </div>
    {result && <>
      <p className="small muted">Up to three matching publications per jurisdiction. Check the full texts, dates and current status before relying on an extract.</p>
      <div className="library-compare">{result.map(group => <section className="card card-pad col gap-12" key={group.region}>
        <h3>{group.region}</h3>
        {!group.items.length && <p className="small muted">No matching publication in the practice library.</p>}
        {group.items.map(item => <article key={item.id}>
          <Reference item={item} open={open} />
          <p className="record-excerpt small">{item.excerpt}</p>
        </article>)}
        {group.more && <p className="small muted">Additional results available in Published law.</p>}
      </section>)}</div>
    </>}
  </div>
}
