import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useApi, useDebounced } from '../lib/hooks'
import { ErrorState, Field } from './ui'

const questions = {
  en: ['Who is the other party?', 'Has a case already been filed?', 'Court and case number, if known', 'Next hearing or response date, if known', 'What outcome would help you?'],
  hi: ['दूसरे पक्ष का नाम क्या है?', 'क्या मामला दर्ज हो चुका है?', 'अदालत और केस नंबर, यदि पता हो', 'अगली सुनवाई या जवाब की तारीख, यदि पता हो', 'आप क्या परिणाम चाहते हैं?'],
  ta: ['எதிர்த் தரப்பினர் யார்?', 'ஏற்கனவே வழக்கு பதிவு செய்யப்பட்டுள்ளதா?', 'நீதிமன்றம் மற்றும் வழக்கு எண் தெரிந்தால்', 'அடுத்த விசாரணை அல்லது பதிலளிக்கும் தேதி தெரிந்தால்', 'நீங்கள் எதிர்பார்க்கும் தீர்வு என்ன?'],
}

export function IntakeFields({ value, onChange }) {
  const set = patch => onChange({ ...value, ...patch })
  const q = questions[value?.language]
  return <div className="col gap-12">
    <label className="check"><input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked
      ? { language: 'en', opponent: '', has_proceedings: false, reference: '', goal: '', deadline: null } : null)} />
      Add a guided case summary · English / हिन्दी / தமிழ்</label>
    {value && <div className="card card-pad col gap-12" lang={value.language}>
      <select aria-label="Question language" className="select" value={value.language} onChange={e => set({ language: e.target.value })}>
        <option value="en">English</option><option value="hi">हिन्दी</option><option value="ta">தமிழ்</option>
      </select>
      <Field label={q[0]}><input className="input" maxLength={160} value={value.opponent} onChange={e => set({ opponent: e.target.value })} /></Field>
      <label className="check"><input type="checkbox" checked={value.has_proceedings} onChange={e => set({ has_proceedings: e.target.checked, reference: '' })} />{q[1]}</label>
      {value.has_proceedings && <Field label={q[2]}><input className="input" value={value.reference} maxLength={120} onChange={e => set({ reference: e.target.value })} /></Field>}
      <Field label={q[3]}><input className="input" type="date" value={value.deadline || ''} onChange={e => set({ deadline: e.target.value || null })} /></Field>
      <Field label={q[4] + ' *'}><textarea className="textarea" required maxLength={600} rows={2} value={value.goal} onChange={e => set({ goal: e.target.value })} /></Field>
    </div>}
  </div>
}

export function IntakeSummary({ intake }) {
  if (!intake) return null
  return <div className="notice col gap-4 mt-12">
    <b>Client’s goal</b><span>{intake.goal}</span>
    {intake.opponent && <span>Other party · {intake.opponent}</span>}
    {intake.has_proceedings && <span>Already filed · {intake.reference || 'Confirm the case number'}</span>}
    {intake.deadline && <span>Reported date · {intake.deadline} · Confirm with client</span>}
  </div>
}

export function ConflictSearch({ request }) {
  const [names, setNames] = useState(request.intake?.opponent || '')
  const search = useDebounced(names)
  const result = useApi('/conflicts/search', { body: {
    names: [request.client.name, ...search.split('\n').map(s => s.trim()).filter(Boolean)], exclude_request: request.id,
  } })
  return <section className="col gap-8">
    <b>Conflict review</b>
    <Field label="Other parties and aliases" hint="One per line, up to nine. Client name included automatically.">
      <textarea className="textarea" rows={2} value={names} onChange={e => setNames(e.target.value)} maxLength={1800} />
    </Field>
    {search !== names || result.loading ? <span className="small muted">Checking practice records…</span>
      : result.error ? <ErrorState error={result.error} onRetry={result.reload} />
        : result.data?.groups.map(g => <div key={g.name} className="card card-pad col gap-4 small">
          <b>{g.name} · {g.matches.length ? 'Review possible matches' : 'No matching names'}</b>
          {g.matches.map((m, i) => <div key={i}>
            <span>{m.role} · {m.name} · {m.status} · </span>
            {m.case_id ? <Link className="link" to={`/lawyer/cases/${m.case_id}`} target="_blank" rel="noreferrer">{m.subject} ↗</Link> : m.subject}
          </div>)}
          {g.more && <span>More results available. Narrow the name.</span>}
        </div>)}
    <p className="tiny muted">Checks words in client, opponent and counsel names across this practice’s cases and consultation records. Check aliases, affiliations and any separate records before deciding.</p>
  </section>
}
