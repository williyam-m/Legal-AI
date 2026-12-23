import { useState } from 'react'
import { api } from '../lib/api'
import { fmtDate, fromInputs } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useEvent } from '../lib/realtime'
import { TaskModal } from './TaskTools'
import { Confirm, ErrorState, Field, Modal, useToast } from './ui'

export default function CourtRecords({ matter, onChange }) {
  const toast = useToast()
  const path = `/cases/${matter.id}/court-records`
  const [offset, setOffset] = useState(0)
  const list = useApi(path, { query: { offset } })
  const [modal, setModal] = useState(null)
  const [action, setAction] = useState(null)
  const [time, setTime] = useState('')
  const [attendance, setAttendance] = useState(false)
  const [busy, setBusy] = useState(false)
  useEvent('court.updated', e => { if (e.case_id === matter.id) list.reload() })
  const send = async (action, body) => {
    if (busy) return
    setBusy(true)
    try {
      const r = await api(path + '/' + action, { method: 'POST', body })
      toast(action === 'watch' ? (r.watching ? 'Daily checks enabled' : 'Daily checks stopped') : r.decision ? 'Court record reviewed' : `${r.added} new entries · ${r.duplicates} duplicates skipped`)
      setModal(null)
      setOffset(0)
      list.reload()
      onChange()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const upload = async e => {
    const f = e.target.files[0]
    if (!f) return
    e.target.value = ''
    try {
      if (f.size > 1000000) throw new Error()
      await send('import', JSON.parse(await f.text()))
    } catch { toast('Choose a valid JSON record file up to 1 MB.', { error: true }) }
  }
  const schedule = () => {
    send(`${modal.id}/review`, { action: 'schedule', hearing: {
      starts_at: fromInputs(modal.next_hearing, time), client_must_attend: attendance, purpose: 'Hearing',
    } })
  }
  return <div className="card card-pad col gap-12 mt-16" style={{ overflowWrap: 'anywhere' }}>
    <div className="row wrap between"><h3>Court records</h3>
      {matter.cnr_number && <div className="row wrap">
        <button className="btn btn-sm" disabled={busy} onClick={() => setModal('import')}>Import records</button>
        {list.data?.configured && <button className="btn btn-sm" disabled={busy} onClick={() => setModal('sync')}>Sync court feed</button>}
      </div>}
    </div>
    <p className="small muted">{matter.cnr_number ? `CNR ${matter.cnr_number} · Verify changes before scheduling. Review is private to your practice.`
      : 'Enter a CNR in the case details to match incoming court records.'}</p>
    {(list.data?.watching || (matter.cnr_number && matter.status !== 'closed' && list.data?.configured)) &&
      <div className="row between wrap small">
        <span>{list.data.watching ? !list.data.configured ? 'Court provider unavailable' : list.data.checked
          ? (list.data.failed ? 'Check failed · ' : 'Last checked · ') + fmtDate(list.data.checked) : 'First check pending' : 'Daily checks are off'}</span>
        <button className="btn btn-sm" disabled={busy} onClick={() => list.data.watching
          ? send('watch', { cnr: null }) : setModal('watch')}>{list.data.watching ? 'Stop daily checks' : 'Enable daily checks'}</button>
      </div>}
    {modal === 'watch' && <Confirm title="Enable daily checks?" message={`Your configured provider will receive CNR ${matter.cnr_number} for daily checks. New records wait for your review. Closing the case or changing its CNR stops checks.`}
      onClose={() => setModal(null)} onConfirm={() => send('watch', { cnr: matter.cnr_number })} confirmLabel="Enable checks" />}
    {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
    {list.data?.items.map(r => <article key={r.id} className="col gap-8">
      <hr />
      <div className="row wrap between"><b>{r.reference}</b><span className="small muted">{r.origin === 'feed' ? 'Provider feed' : 'Imported file'} · {r.issued}</span></div>
      <p className="small prewrap">{r.summary}</p>
      <div className="row wrap small">
        <a className="link" target="_blank" rel="noreferrer" href={r.source_url}>Source · {new URL(r.source_url).hostname} ↗</a>
        {r.cnr === matter.cnr_number && r.decision !== 'dismiss' &&
          <button className="btn btn-sm" onClick={() => setAction(r)}>Assign follow-up</button>}
        {r.next_hearing && <span>Listed for {fmtDate(r.next_hearing)}</span>}
      </div>
      {r.decision ? <span className="small muted">{{ record: 'Recorded', schedule: 'Scheduled', dismiss: 'Dismissed' }[r.decision]} · {fmtDate(r.decided_at)}</span> : <div className="row wrap">
        {r.cnr === matter.cnr_number && <>
          {r.next_hearing && <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => { setTime(''); setAttendance(false); setModal(r) }}>Review hearing</button>}
          <button className="btn btn-sm" disabled={busy} onClick={() => send(`${r.id}/review`, { action: 'record' })}>Record privately</button>
        </>}
        <button className="btn btn-sm" disabled={busy} onClick={() => send(`${r.id}/review`, { action: 'dismiss' })}>Dismiss</button>
      </div>}
    </article>)}
    {(offset > 0 || list.data?.more) && <div className="row">
      <button className="btn btn-sm" disabled={!offset} onClick={() => setOffset(offset-20)}>Previous</button>
      <button className="btn btn-sm" disabled={!list.data?.more} onClick={() => setOffset(offset+20)}>Next</button>
    </div>}
    {action && <TaskModal caseId={matter.id} caseTitle={matter.title} onClose={() => setAction(null)} onSaved={onChange}
      initial={{ title: 'Follow up · ' + action.reference, description: [action.issued, action.summary, action.source_url].join('\n').slice(0, 4000),
        privateOnly: true, priority: 'high', kind: 'filing' }} />}
    {modal === 'sync' && <Confirm title="Sync court feed?" message={`This sends CNR ${matter.cnr_number} to the configured court provider. Review all new entries before scheduling.`}
      onClose={() => setModal(null)} onConfirm={() => send('sync')} confirmLabel="Sync records" />}
    {modal === 'import' && <Modal title="Import court records" onClose={busy ? undefined : () => setModal(null)}>
      <p>Choose a JSON file from your court data provider. Check the CNR and source links. Imports leave scheduled hearings unchanged.</p>
      <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }} className="notice small">{JSON.stringify({
        cnr: matter.cnr_number, records: [{ reference: 'Order identifier', issued: 'YYYY-MM-DD', summary: 'Order summary', source_url: 'https://example.org/order', next_hearing: 'YYYY-MM-DD' }],
      }, null, 2)}</pre>
      <Field label="Court data" hint="Up to 100 entries. Omit next_hearing when no date is listed."><input disabled={busy} type="file" accept=".json" onChange={upload} /></Field>
    </Modal>}
    {modal?.id && <Modal title="Confirm hearing" onClose={busy ? undefined : () => setModal(null)}
      footer={<button className="btn btn-primary" disabled={busy || !time} onClick={schedule}>Schedule & notify client</button>}>
      <p>{modal.reference} · {modal.next_hearing}</p>
      <a className="link" target="_blank" rel="noreferrer" href={modal.source_url}>Check original order ↗</a>
      <p className="small muted">Adds a hearing. Existing appointments stay on the calendar.</p>
      <Field label="Time (IST)"><input type="time" className="input" value={time} onChange={e => setTime(e.target.value)} /></Field>
      <label className="check"><input type="checkbox" checked={attendance} onChange={e => setAttendance(e.target.checked)} />Client must attend</label>
    </Modal>}
  </div>
}
