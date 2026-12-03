import { Link } from 'react-router-dom'
import {
  ArrowRight, BellRing, Bot, Brain, Briefcase, CalendarSync, ClipboardList, FileSearch, Gavel, Inbox, PhoneIncoming,
  PhoneOutgoing, Settings2, ShieldCheck, Sparkles, UserRoundPlus, Users, ArrowRightLeft, Video,
} from 'lucide-react'
import { useScrollScenes } from '../../lib/scroll'
import { CtaBand, FeatureGrid, Points, Rail, ScrollHero, ScrubHead, ScrubText, Tilt } from '../../components/landing/Motion'

const FAQ = [
  ['What can the assistant do on my behalf?', 'Answer client chats and calls when you are away, share hearing dates and case stage, book appointments into your free slots, take messages, request pending documents and flag emergencies. You choose exactly which of these it may do.'],
  ['Will it give legal advice to my clients?', 'No. It shares facts from your records and general legal information, and passes anything that needs your judgement to you as a task.'],
  ['Does it work with Google Calendar?', 'Yes. Connect your Google account to copy hearings and appointments to Google, and block busy times from Google so the assistant never double-books you. You can also subscribe from any calendar app.'],
  ['How are reminders sent?', 'By in-app message or an automated phone call in the app, at the times you choose (for example 48 hours and 3 hours before a hearing). Quiet hours are respected.'],
  ['Can my support staff work with clients too?', 'Yes. Add lawyers and support staff to your practice, then hand a client to a colleague in one step. The conversation, call history, cases, documents, calendar entries and reminders move together, with a handover brief in the case file. Clients can ask to switch as well.'],
  ['Are calls recorded?', 'Calls stay peer-to-peer. When transcripts are on, each side’s speech is written out live, and the transcript and a summary are saved to the case memory. Both sides see that the call is being transcribed, and you can turn it off.'],
  ['Is client data safe?', 'Each practice is fully separated. Messages, documents, voice notes, call transcripts, notes and drafts are encrypted at rest (AES-256-GCM), calls are encrypted in transit (WebRTC DTLS-SRTP), files are served through short-lived links, and every action the assistant takes is logged for you.'],
]

const SETUP = [
  ['Create your profile', 'Practice areas, courts, languages and fees. Appear in your district’s directory.', UserRoundPlus],
  ['Shape your assistant', 'Name, tone, office hours and exactly what it may do for you.', Sparkles],
  ['Bring your matters', 'Add clients and cases, or accept requests from the directory.', Briefcase],
  ['Get back to court', 'Your assistant handles the follow-ups. You see everything it did.', Gavel],
]

export default function ForLawyers() {
  useScrollScenes()
  return (
    <div className="landing">
      <ScrollHero
        variant="court"
        eyebrow={<><b>Lawyers</b>For advocates, chambers and law firms</>}
        title={<>Your practice, <span className="serif">on autopilot</span> while you're in court.</>}
        lede="Clients, cases, hearings, documents and calendar in one workspace - plus a personal assistant that answers clients, books meetings and sends reminders the way you want."
        actions={<>
          <Link to="/signup?role=lawyer" className="btn btn-primary btn-lg">Join as a lawyer <ArrowRight /></Link>
          <Link to="/signin" className="btn btn-lg">Sign in</Link>
        </>}
        captions={['Clients', 'Hearings', 'Documents', 'Reminders']}
        outro={<>A practice built to stand on <span className="serif">solid ground.</span></>}
      />

      <section className="band ink">
        <div className="container">
          <div className="showcase">
            <div>
              <ScrubHead>
                <span className="kicker">Inbound</span>
                <h2 className="h2">Never miss <span className="serif">a client again.</span></h2>
                <p className="sub">When you are away, busy or simply don't pick up, your assistant answers - by chat or on a call - and logs everything it did.</p>
              </ScrubHead>
              <Points items={[
                [PhoneIncoming, 'Picks up calls', 'Takes the call after your ring time, speaks the client’s language, and summarises it for you.'],
                [CalendarSync, 'Books into free slots', 'Respects your office hours, buffers and notice period. You get notified instantly.'],
                [ShieldCheck, 'Escalates emergencies', 'Arrest, custody or same-day deadlines? You get an urgent alert and a task.'],
              ]} />
            </div>
            <Tilt>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Assistant activity</span></div>
                <div className="mock-body">
                  {[['Answered a call from Ravi Kumar', 'Shared the hearing on Thu, 10:30 AM', '2m'], ['Booked an appointment', 'Divya S. · Phone call · Tue 4:00 PM', '18m'], ['Flagged an urgent matter', '“Police came home asking for my brother”', '1h'], ['Sent a hearing reminder', 'Call answered · client confirmed', '3h']].map(([t, s, w]) => (
                    <div key={t} className="m-row"><Bot size={16} /><div><b>{t}</b><div className="tiny muted">{s}</div></div><span className="when">{w}</span></div>
                  ))}
                </div>
              </div>
            </Tilt>
          </div>
        </div>
      </section>

      <section className="band">
        <div className="container">
          <div className="showcase flip">
            <Tilt flip>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Scheduled reminders</span></div>
                <div className="mock-body">
                  {[['Hearing reminder', 'Call · Ravi Kumar · STC 1187/2026', 'Wed 10:30'], ['Hearing reminder', 'Call · Ravi Kumar · 3 h before', 'Thu 07:30'], ['Document request', 'Message · Divya S. · Marriage certificate', 'Now'], ['Appointment reminder', 'Message · 1 h before', 'Tue 15:00']].map(([t, s, w]) => (
                    <div key={s} className="m-row"><BellRing size={16} /><div><b>{t}</b><div className="tiny muted">{s}</div></div><span className="when">{w}</span></div>
                  ))}
                </div>
              </div>
            </Tilt>
            <div>
              <ScrubHead>
                <span className="kicker">Outbound</span>
                <h2 className="h2">Clients show up <span className="serif">prepared.</span></h2>
                <p className="sub">Add a hearing once. Reminders are planned automatically - by message or a short phone call - and re-planned if the date moves.</p>
              </ScrubHead>
              <Points items={[
                [PhoneOutgoing, 'Reminder calls', 'The assistant calls, reads out the details and asks the client to confirm.'],
                [ClipboardList, 'Document chasers', 'Ask for a document once; reminders follow until it is uploaded.'],
                [Settings2, 'Your rules', 'Channels, timings, quiet hours and retries - configured per lawyer.'],
              ]} />
            </div>
          </div>
        </div>
      </section>

      <section className="statement">
        <div className="container">
          <ScrubText text="You studied law to argue cases, not to chase clients for documents at ten at night. Let your assistant handle the follow-ups." />
        </div>
      </section>

      <section className="band soft">
        <div className="container">
          <ScrubHead>
            <span className="kicker">Workspace</span>
            <h2 className="h2">Everything a practice needs, <span className="serif">nothing it doesn't.</span></h2>
          </ScrubHead>
          <FeatureGrid items={[
            [Inbox, 'Consultation requests', 'New enquiries from the directory land in one inbox. Accept, decline or add clients yourself.'],
            [Briefcase, 'Indian case workflows', 'Process tracks for bail, trials, Section 138, divorce, MACT, consumer, writs and more.'],
            [Brain, 'Case memory', 'Every message, note, hearing and document becomes searchable memory, with an always-fresh case brief.'],
            [FileSearch, 'Smart documents', 'Scans in English and Tamil are read for you. Case numbers, CNR, sections and next dates are picked out.'],
            [CalendarSync, 'Calendar & Google sync', 'Hearings, appointments and busy blocks in one view, synced both ways with Google Calendar.'],
            [Users, 'Client portal included', 'Clients see their stages, hearings and to-dos - so they call you less and trust you more.'],
            [Video, 'Video calls & screen sharing', 'Meet clients face to face and walk them through a draft on screen. Movable live captions, minimise or pop out to picture-in-picture, and an encrypted transcript saved to the case.'],
            [ArrowRightLeft, 'Team handovers', 'Hand a client to a colleague or the support team with every message, call, document and case attached.'],
          ]} />
        </div>
      </section>

      <Rail ink kicker="Get started" title={<>Set up in <span className="serif">ten minutes.</span></>} steps={SETUP} />

      <section className="band">
        <div className="container">
          <ScrubHead>
            <span className="kicker">Questions</span>
            <h2 className="h2">Everything you'd <span className="serif">want to know.</span></h2>
            <div className="faq">
              {FAQ.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}
            </div>
          </ScrubHead>
        </div>
      </section>

      <CtaBand className="ink">
        <h2 className="h2" style={{ margin: '0 auto' }}>Spend your time on <span className="serif">the law.</span></h2>
        <div className="hero-cta">
          <Link to="/signup?role=lawyer" className="btn btn-lg" style={{ background: 'var(--invert-fg)', color: 'var(--invert-bg)' }}>Create your practice <ArrowRight /></Link>
        </div>
      </CtaBand>
    </div>
  )
}
