import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, Plus, Timer } from 'lucide-react'
import { api, downloadFile } from '../../lib/api'
import { dayKey, fmtDate } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'
import { Confirm, ErrorState, Field, Modal, PageLoader, Segmented, useToast } from '../../components/ui'
import '../../styles/billing.css'

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
const money = paise => currency.format(paise / 100)
const today = () => dayKey(new Date())
const sum = lines => lines.reduce((n, line) => n + line.amount, 0)

function paise(value) {
  const [rupees, fraction = ''] = value.split('.')
  return Number(rupees) * 100 + Number(fraction.padEnd(2, '0'))
}

function Amount({ label, name, max, min = 100, value }) {
  return <Field label={label}>
    <input type="number" className="input" name={name} required min={min / 100} max={max / 100}
      inputMode="decimal" step="0.01" defaultValue={value} onKeyDown={e => { if (/^[eE+-]$/.test(e.key)) e.preventDefault() }}
      onInput={e => e.target.setCustomValidity(/^\d+(\.\d{1,2})?$/.test(e.target.value) ? '' : 'Enter rupees with up to two decimal places.')} />
  </Field>
}

function Running({ start }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.max(0, Math.floor((now - Date.parse(start)) / 1000))
  return <b className="fee-clock">{Math.floor(seconds / 60)}m {seconds % 60}s</b>
}

function WorkLine({ item }) {
  return <div className="fee-line">
    <div className="grow">
      <span className="small muted">{fmtDate(item.worked)} {item.author && ' · ' + item.author} {item.code && ' · ' + item.code}</span>
      <p>{item.narrative}</p>
      <span className="small muted">{item.minutes === 0 ? 'Fixed fee' :
        `${item.minutes === null ? 'Running' : item.minutes + ' min'} · ${money(item.rate)} / hour`}</span>
    </div>
    {item.minutes === null ? <Running start={item.started} /> : <b>{money(item.amount)}</b>}
  </div>
}

function Form({ label, submit, close, children, confirm = label }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const save = async e => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try { await submit(Object.fromEntries(new FormData(e.currentTarget))) }
    catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <Modal title={label} onClose={busy ? undefined : close} footer={<>
    <button className="btn" disabled={busy} onClick={close}>Cancel</button>
    <button className="btn btn-primary" type="submit" form="fee-form" disabled={busy}>{confirm}</button>
  </>}>
    <form className="col gap-12" id="fee-form" onSubmit={save}>
      {children}
      {error && <p role="alert" className="error-text">{error}</p>}
    </form>
  </Modal>
}

function AddWork({ timer, close, submit }) {
  const [kind, setKind] = useState('hour')
  const fixed = !timer && kind === 'fixed'
  const save = f => submit('/entries', { ...f, worked: timer ? today() : f.worked, rate: paise(f.rate),
    minutes: timer ? null : fixed ? 0 : Number(f.minutes) })
  return <Form label={timer ? 'Start timer' : 'Add work'} confirm={timer ? 'Start timer' : 'Save entry'} close={close} submit={save}>
    {timer ? <p className="small muted">The timer keeps running when you leave. Stopping rounds up to the next minute. Review the entry before billing.</p> :
      <Segmented value={kind} onChange={setKind} options={[{ value: 'hour', label: 'Time' }, { value: 'fixed', label: 'Fixed fee' }]} />}
    <Field label="Description" hint="Visible to the client when invoiced."><input className="input" required name="narrative" minLength={3} maxLength={500} /></Field>
    <div className="fee-fields">
      {!timer && <Field label="Work date"><input className="input" required type="date" name="worked" max={today()} defaultValue={today()} /></Field>}
      <Field label="Activity code (optional)"><input className="input" name="code" maxLength={32} pattern="[A-Za-z0-9._\-]*" /></Field>
      {!fixed && !timer && <Field label="Minutes"><input className="input" required type="number" name="minutes" min="1" max="1440" /></Field>}
      <Amount name="rate" max={100000000} label={fixed ? 'Fee (₹)' : 'Hourly rate (₹)'} />
    </div>
  </Form>
}

function Preview({ lines, close, submit, client }) {
  const total = sum(lines)
  return <Form label="Review invoice" confirm="Issue to client" close={close}
    submit={f => submit('/invoices', { ...f, entries: lines.map(r => r.id), total })}>
    <div className="notice">Issuing shares these lines with {client} and locks the entries. Check descriptions, fees and any separate tax requirements.</div>
    {lines.map(item => <WorkLine key={item.id} item={item} />)}
    <div className="row between"><b>Total</b><b>{money(total)}</b></div>
    <div className="fee-fields">
      <Field label="Invoice number"><input className="input" name="number" maxLength={40} required pattern="[A-Za-z0-9][A-Za-z0-9.\/_\-]*" /></Field>
      <Field label="Due date"><input type="date" name="due" min={today()} className="input" required /></Field>
    </div>
  </Form>
}

function RecordPayment({ invoice, submit, close }) {
  const [id] = useState(() => crypto.randomUUID())
  return <Form label="Record payment" close={close} submit={f => submit('/payments', { ...f, amount: paise(f.amount), request_id: id })}>
    <p>Confirm money already received outside Legal AI. The client will see the date, amount and reference.</p>
    <Amount name="amount" min={1} max={invoice.outstanding} value={(invoice.outstanding / 100).toFixed(2)} label="Received (₹)" />
    <Field label="Date received"><input className="input" name="received" required type="date" min={dayKey(invoice.issued)} max={today()} defaultValue={today()} /></Field>
    <Field label="Receipt reference" hint="Use a unique receipt number. Omit bank and card details.">
      <input className="input" name="reference" minLength={2} maxLength={100} required /></Field>
  </Form>
}

function Invoice({ path, manager, onClose, reload }) {
  const { data: d, error, reload: refresh } = useApi(path)
  const toast = useToast()
  const [action, setAction] = useState(null)
  const close = () => setAction(null)
  const submit = async (route, body) => {
    await api(path + route, { method: 'POST', body })
    close()
    refresh()
    reload()
  }
  return <Modal title={d ? 'Invoice ' + d.number : 'Invoice'} onClose={onClose} wide>
    {error ? <ErrorState error={error} onRetry={refresh} /> : !d ? <PageLoader /> :
      <div className="col gap-12 fee-panel">
        <div className="row between wrap"><div><b>{d.practice}</b><p>{d.client} · {d.case_title}</p></div>
          <button className="btn btn-sm" onClick={() => downloadFile(path, 'invoice.docx', { download: true }).catch(e => toast(e.message, { error: true }))}><Download />Download Word</button>
        </div>
        <p className="muted small">Issued {fmtDate(d.issued)} · Due {fmtDate(d.due)}</p>
        {d.voided && <div className="notice">Void · {d.reason}</div>}
        {d.items.map((item, i) => <WorkLine item={item} key={i} />)}
        <div className="row between"><b>Total</b><b>{money(d.total)}</b></div>
        {d.payments.map(r => <div className="row between wrap small" key={r.id}>
          <div><b>{r.reference}</b> · {fmtDate(r.received)} · {money(r.amount)}{r.reversed && <p>Reversed · {r.reason}</p>}</div>
          {manager && !r.reversed && <button className="btn btn-sm" onClick={() => setAction(r)}>Reverse record</button>}
        </div>)}
        <div className="row between"><strong>Balance due</strong><strong>{money(d.outstanding)}</strong></div>
        {manager && !d.voided && <div className="row wrap">
          {d.outstanding > 0 && <button className="btn btn-primary" onClick={() => setAction('pay')}>Record payment</button>}
          {!d.paid && <button className="btn" onClick={() => setAction('void')}>Void invoice</button>}
        </div>}
        {action === 'pay' ? <RecordPayment invoice={d} submit={submit} close={close} /> : action &&
          <Form label={action === 'void' ? 'Void invoice' : 'Reverse record'} close={close}
            submit={f => submit(action === 'void' ? '/void' : `/payments/${action.id}/reverse`, f)}>
            <p>{action === 'void' ? 'Returns all entries to unbilled work. The original invoice stays in history.' :
              'Reopens the amount due. This corrects the record only. No funds will move.'}</p>
            <Field label="Reason shared with client"><input className="input" name="reason" minLength={4} maxLength={250} required /></Field>
          </Form>}
      </div>}
  </Modal>
}

function Pages({ offset, size, more, change }) {
  if (!offset && !more) return null
  return <div className="row">
    <button className="btn btn-sm" disabled={!offset} onClick={() => change(offset - size)}>Previous</button>
    <button className="btn btn-sm" disabled={!more} onClick={() => change(offset + size)}>Next</button>
  </div>
}

export default function Billing({ matter }) {
  const path = `/cases/${matter.id}/billing`
  const [offset, setOffset] = useState(0)
  const [skip, setSkip] = useState(0)
  const { data: d, error, reload, loading } = useApi(path, { query: { offset, skip } })
  const [mode, setMode] = useState(null)
  const [checked, setChecked] = useState([])
  const toast = useToast()
  useEvent('billing.updated', e => { if (e.case_id === matter.id) reload() })
  const close = () => setMode(null)
  const submit = async (route, body, method = 'POST') => {
    await api(path + route, { method, body })
    close()
    setChecked([])
    setOffset(0)
    setSkip(0)
    reload()
  }
  const change = (route, method) => submit(route, undefined, method).catch(e => toast(e.message, { error: true }))
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!d || loading) return <PageLoader />
  const selected = (d.entries || []).filter(e => checked.includes(e.id))
  return <section className="col gap-16 fee-panel">
    <div className="card card-pad row wrap between">
      {d.entries && !d.can_issue ? <h2>Time & fees</h2> :
        <div><span className="small muted">Balance due · INR</span><h2>{money(d.balance)}</h2></div>}
      {d.entries && <div className="row wrap">
        {d.timer_case && d.timer_case !== matter.id ? <Link className="btn" to={`/lawyer/cases/${d.timer_case}?tab=billing`}>View running timer</Link> :
          !d.timer_case && <button className="btn" onClick={() => setMode('timer')}><Timer />Start timer</button>}
        <button className="btn btn-primary" onClick={() => setMode('add')}><Plus />Add work</button>
      </div>}
    </div>
    {d.entries && <div className="card card-pad col gap-12">
      <h3>{d.can_issue ? 'Unbilled work' : 'My unbilled work'}</h3>
      <p className="small muted">{d.can_issue ? 'Select completed entries to prepare an invoice.' : 'The lead lawyer or practice owner reviews completed entries.'} Clients see issued invoices only.</p>
      {d.entries.map(item => <div key={item.id} className="fee-row">
        <label className="fee-choice">
          {d.can_issue && item.minutes !== null && <input type="checkbox" checked={checked.includes(item.id)}
            onChange={e => setChecked(e.target.checked ? [...checked, item.id] : checked.filter(i => i !== item.id))} />}
          <WorkLine item={item} />
        </label>
        <div className="row">
          {item.minutes === null && <button className="btn btn-sm" onClick={() => change(`/entries/${item.id}/stop`)}>Stop timer</button>}
          <button className="btn btn-ghost btn-sm" onClick={() => setMode({ remove: item })}>Discard</button>
        </div>
      </div>)}
      <Pages offset={skip} size={100} more={d.more_entries} change={v => { setSkip(v); setChecked([]) }} />
      {!!selected.length && <div className="row between wrap">
        <b>{selected.length} selected · {money(sum(selected))}</b>
        <button className="btn btn-primary" onClick={() => setMode({ lines: selected })}>Review invoice</button>
      </div>}
    </div>}
    {(!d.entries || d.can_issue) && <div className="card card-pad col gap-12">
      <h3>Invoices</h3>
      {!d.invoices.length && <p className="small muted">No invoices on this page.</p>}
      {d.invoices.map(i => <div className="fee-row" key={i.id}>
        <div className="grow"><b>{i.number}</b><p className="muted small">{fmtDate(i.issued)} · {money(i.total)}</p></div>
        <span className="small">{i.voided ? 'Void' : !i.outstanding ? 'Paid' : `${money(i.outstanding)} ${i.due < today() ? 'overdue since' : 'due'} ${fmtDate(i.due)}`}</span>
        <button className="btn btn-sm" onClick={() => setMode({ invoice: i.id })}>View invoice</button>
      </div>)}
      <Pages offset={offset} size={20} more={d.more} change={setOffset} />
    </div>}
    {(mode === 'add' || mode === 'timer') && <AddWork timer={mode === 'timer'} close={close} submit={submit} />}
    {mode?.remove && <Confirm danger title="Discard work entry?" message={mode.remove.narrative} confirmLabel="Discard" onClose={close}
      onConfirm={() => change('/entries/' + mode.remove.id, 'DELETE')} />}
    {mode?.lines && <Preview client={matter.client?.name || 'your client'} lines={mode.lines} close={close} submit={submit} />}
    {mode?.invoice && <Invoice path={path + '/invoices/' + mode.invoice} manager={d.can_issue} onClose={close} reload={reload} />}
  </section>
}
