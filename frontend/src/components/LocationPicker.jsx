import { useEffect, useState } from 'react'
import { MapPin } from 'lucide-react'
import { useDistricts, useStates } from '../lib/hooks'
import { Field, Modal } from './ui'

/** State + district selects (district list follows the chosen state). */
export function StateDistrictFields({ state, district, onChange, allowAnyDistrict = false, required = false }) {
  const states = useStates()
  const districts = useDistricts(state)
  return (
    <div className="grid-2">
      <Field label="State">
        <select className="select" value={state || ''} required={required}
          onChange={(e) => onChange({ state: e.target.value, district: '' })}>
          {!state && <option value="">Choose a state</option>}
          {(states || [{ name: state }]).filter((s) => s.name).map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
        </select>
      </Field>
      <Field label="District">
        <select className="select" value={district || ''} required={required && !allowAnyDistrict}
          onChange={(e) => onChange({ state, district: e.target.value })} disabled={!state}>
          <option value="">{allowAnyDistrict ? 'All districts' : 'Choose a district'}</option>
          {(districts || (district ? [district] : [])).map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </Field>
    </div>
  )
}

/** Pill button showing the current location, opening a picker. */
export function LocationButton({ state, district, onChange }) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState({ state, district })
  useEffect(() => { setDraft({ state, district }) }, [state, district, open])
  return (
    <>
      <button type="button" className="loc-btn" onClick={() => setOpen(true)}>
        <MapPin />{district ? `${district}, ` : ''}{state || 'All of India'}
      </button>
      {open && (
        <Modal title="Change location" onClose={() => setOpen(false)} footer={(
          <>
            <button className="btn" onClick={() => setOpen(false)}>Cancel</button>
            <button className="btn btn-primary" onClick={() => { onChange(draft); setOpen(false) }}>Show lawyers</button>
          </>
        )}>
          <p className="muted small">See lawyers who practise in your area. Leave the district empty to see the whole state.</p>
          <StateDistrictFields state={draft.state} district={draft.district} allowAnyDistrict onChange={setDraft} />
        </Modal>
      )}
    </>
  )
}
