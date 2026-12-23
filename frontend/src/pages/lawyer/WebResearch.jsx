import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Copy, Globe, Search, SlidersHorizontal, Sparkles, X } from 'lucide-react'
import { Empty, Field, useToast } from '../../components/ui'
import { api, readNdjson } from '../../lib/api'
import { fmtDate, fmtDateTime } from '../../lib/format'
import '../../styles/web-research.css'

const SITES = [
  ['any', 'All websites'], ['sci.gov.in', 'Supreme Court of India'], ['indiacode.nic.in', 'India Code · nic.in'],
  ['ecourts.gov.in', 'eCourts'], ['gov.in', 'Government · gov.in'],
]
const PERIODS = [['any', 'Any time'], ['day', 'Past day'], ['month', 'Past month'], ['year', 'Past year']]
const EXAMPLES = [
  ['Neutral citation search', 'Supreme Court of India neutral citation search', 'sci.gov.in'],
  ['Arbitration and Conciliation Act', 'Arbitration and Conciliation Act 1996', 'indiacode.nic.in'],
  ['eCourts case status', 'Case status by CNR number', 'ecourts.gov.in'],
]

export default function WebResearch({ languages, preferred }) {
  const [query, setQuery] = useState('')
  const [site, setSite] = useState('any')
  const [period, setPeriod] = useState('any')
  const [language, setLanguage] = useState(preferred || 'en')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [active, setActive] = useState(null)
  const [optionsOpen, setOptionsOpen] = useState(false)
  const current = useRef(null)
  const input = useRef(null)
  const toast = useToast()
  useEffect(() => () => current.current?.abort(), [])

  const search = async e => {
    e.preventDefault()
    if (current.current || query.trim().length < 2) return
    const controller = new AbortController()
    current.current = controller
    setBusy(true)
    setOptionsOpen(false)
    setResult(null)
    setActive(null)
    setError('')
    const request = { query: query.trim(), site, time_range: period, language }
    try {
      const response = await api('/research/web', { method: 'POST', body: request, raw: true, signal: controller.signal })
      let complete = false
      await readNdjson(response, event => {
        if (controller.signal.aborted) return
        if (event.type === 'sources') setResult({ ...event, request, findings: [] })
        if (event.type === 'summary') setResult(prev => ({ ...prev, findings: event.findings, status: event.status }))
        if (event.type === 'done') complete = true
      })
      if (!complete && !controller.signal.aborted) setError('The connection closed early. Try searching again.')
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message)
    } finally {
      if (current.current === controller) {
        current.current = null
        setBusy(false)
      }
    }
  }

  const clear = () => {
    current.current?.abort()
    current.current = null
    setBusy(false)
    setActive(null)
    setResult(null)
    setError('')
    setQuery('')
    input.current?.focus()
  }
  const cite = finding => {
    setActive(finding)
    document.getElementById('web-source-' + finding.source)?.focus()
  }
  const copy = async () => {
    const cited = new Set(result.findings.map(f => f.source))
    const text = [
      result.request.query, 'Web research · ' + fmtDateTime(result.searched_at) + ' IST',
      ...result.findings.map(f => f.point + ' [' + f.source + ']'),
      '', 'Search excerpts · Check the original sources before citing.',
      ...result.sources.filter(s => cited.has(s.n)).map(s => '[' + s.n + '] ' + s.title + '\n' + s.url),
    ].join('\n')
    try { await navigator.clipboard.writeText(text); toast('Summary and sources copied') }
    catch { toast('Clipboard unavailable. Select the text to copy it.', { error: true }) }
  }

  return <section className="web-research col gap-16" aria-label="Public web research">
    <form className="card card-pad col gap-12" onSubmit={search}>
      <div className="row between wrap">
        <h3 className="row"><Globe size={17} />Search the public web</h3>
        {(query || result || busy || error) && <button className="btn btn-ghost btn-sm" type="button" onClick={clear}>
          <X />{busy ? 'Cancel search' : 'Clear search'}
        </button>}
      </div>
      <div className="web-query">
        <input className="input" type="search" aria-label="Web search terms" aria-describedby="public-search-notice"
          autoComplete="off" maxLength={400} value={query} ref={input} readOnly={busy}
          placeholder="Search by legal issue, statute or public citation" onChange={e => setQuery(e.target.value)} />
        <button className="btn btn-primary" disabled={busy || query.trim().length < 2}>
          {busy ? <span className="spinner" /> : <Search />}Search web
        </button>
      </div>
      <button type="button" className="btn btn-sm btn-wrap web-toggle" aria-expanded={optionsOpen} aria-controls="web-options"
        onClick={() => setOptionsOpen(v => !v)}><SlidersHorizontal />
        {optionsOpen ? 'Hide filters' : 'Filters · ' + Object.fromEntries(SITES)[site] + ' · ' + Object.fromEntries(PERIODS)[period]}
      </button>
      <div className="grid-3" id="web-options">
        <Field label="Search sites"><select className="select" disabled={busy} value={site} onChange={e => setSite(e.target.value)}>
          {SITES.map(([value, title]) => <option key={value} value={value}>{title}</option>)}
        </select></Field>
        <Field label="Time range"><select className="select" disabled={busy} value={period} onChange={e => setPeriod(e.target.value)}>
          {PERIODS.map(([value, title]) => <option key={value} value={value}>{title}</option>)}
        </select></Field>
        <Field label="Summary language"><select className="select" disabled={busy} value={language} onChange={e => setLanguage(e.target.value)}>
          {(languages || [{ code: 'en', label: 'English' }]).map(l => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select></Field>
      </div>
      <p className="small muted" id="public-search-notice">External search engines receive your search terms. Leave out private client details. Your matters, files and previous questions stay separate.</p>
    </form>
    {error && <p role="alert" className="notice strong">{error}</p>}
    {!result && !busy && !error && <div className="col gap-8">
      <span className="label">Try a search</span>
      <div className="row wrap">{EXAMPLES.map(([label, terms, scope]) =>
        <button className="btn btn-sm btn-wrap" key={label} onClick={() => {
          setQuery(terms); setSite(scope); setPeriod('any'); input.current?.focus()
        }}>{label}</button>)}</div>
    </div>}
    {busy && <div className="row muted small" role="status"><span className="spinner" />
      {result ? 'Preparing a summary from search excerpts…' : 'Searching the web…'}
    </div>}
    {result && <>
      <div className="col gap-4">
        <h3>{result.request.query}</h3>
        <p className="small muted">{result.sources.length} {result.sources.length === 1 ? 'result' : 'results'} · {Object.fromEntries(SITES)[result.request.site]} · {Object.fromEntries(PERIODS)[result.request.time_range]} · Searched {fmtDateTime(result.searched_at)} IST</p>
        {result.partial && <p className="small muted">An engine could not respond. Results may be incomplete.</p>}
        {result.request.time_range !== 'any' && <p className="small muted">Search engines estimate dates. Confirm publication and effective dates in the originals.</p>}
      </div>
      {!result.sources.length ? <div className="card"><Empty icon={Search} title="No matching sources">
        Try fewer terms, more sites or a wider time range.
      </Empty></div> : <>
        {result.status === 'unavailable' && <p className="notice small">The AI summary is unavailable. You can still review the sources below.</p>}
        {result.status === 'insufficient' && <p className="notice small">The excerpts didn’t support a cited summary. Review the original sources or refine the search.</p>}
        {result.findings.length > 0 && <section className="card card-pad col gap-12">
          <div className="row between wrap"><h3 className="row"><Sparkles size={17} />AI summary</h3>
            <button className="btn btn-sm" onClick={copy}><Copy />Copy with sources</button>
          </div>
          {result.findings.map((f, i) => <p key={i}>{f.point} <button className={'cite' + (active === f ? ' on' : '')}
            aria-label={'Show source ' + f.source} onClick={() => cite(f)}>{f.source}</button></p>)}
          <p className="small muted">Based on search excerpts. Check the full text, dates and authority before relying on a finding.</p>
        </section>}
        <h3>Web sources</h3>
        {result.sources.map(s => <article key={s.n} id={'web-source-' + s.n} tabIndex={-1}
          className={'source-card' + (active?.source === s.n ? ' on' : '')}>
          <div className="row wrap small muted"><span className="badge">{s.n}</span>
            {s.domain}{s.government_domain && <span className="badge">Government domain</span>}
            {s.published && <span>Published {fmtDate(s.published, { year: true })}</span>}
          </div>
          <a className="web-title" href={s.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{s.title} <ArrowUpRight size={15} /></a>
          {s.snippet && <p className="small">{active?.source === s.n && s.snippet.includes(active.quote)
            ? <Highlighted text={s.snippet} quote={active.quote} /> : s.snippet}</p>}
        </article>)}
      </>}
    </>}
  </section>
}

function Highlighted({ text, quote }) {
  const start = text.indexOf(quote)
  return <>{text.slice(0, start)}<mark>{quote}</mark>{text.slice(start + quote.length)}</>
}
