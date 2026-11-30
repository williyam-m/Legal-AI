import { Link } from 'react-router-dom'
import { BadgeCheck, Briefcase, Languages, MapPin, Star } from 'lucide-react'
import { inr } from '../lib/format'
import { Avatar } from './ui'

export default function LawyerCard({ lawyer, to }) {
  const l = lawyer
  return (
    <Link to={to || `/lawyers/${l.slug}`} className="card card-link lawyer-card">
      <div className="row-top">
        <Avatar name={l.name} initials={l.initials} size="lg" online={l.online} />
        <div className="grow">
          <div className="row gap-4">
            <h3 className="ellipsis" style={{ fontSize: 16 }}>{l.name}</h3>
            {l.verified && <BadgeCheck size={16} aria-label="Verified" />}
          </div>
          <p className="muted small clamp-2 mt-4">{l.headline}</p>
        </div>
      </div>
      <div className="tags">
        {l.practice_areas.slice(0, 3).map((p) => <span key={p.key} className="badge badge-soft">{p.label}</span>)}
      </div>
      <div className="col gap-4 small muted">
        <span className="row gap-4"><MapPin size={14} />{l.city || l.district}, {l.state}</span>
        <span className="row gap-4"><Languages size={14} />{l.languages.map((x) => x.label).join(', ')}</span>
        {l.years_of_practice != null && <span className="row gap-4"><Briefcase size={14} />{l.years_of_practice} years of practice</span>}
      </div>
      <div className="row between" style={{ marginTop: 'auto', paddingTop: 12, borderTop: '1px solid var(--line)' }}>
        <span className="rating"><Star />{l.rating ? l.rating.toFixed(1) : 'New'}<span className="muted small" style={{ fontWeight: 400 }}>({l.rating_count})</span></span>
        <span className="small">
          {l.consultation_fee != null ? <><b>{inr(l.consultation_fee)}</b> <span className="muted">/ consultation</span></> : <span className="muted">Fee on request</span>}
        </span>
      </div>
      {(!l.accepting_clients || l.availability !== 'available') && (
        <span className="badge" style={{ alignSelf: 'flex-start' }}>
          {!l.accepting_clients ? 'Not taking new clients' : l.availability === 'busy' ? 'Busy - replies may be slower' : 'Away'}
        </span>
      )}
    </Link>
  )
}
