import { Link } from 'react-router-dom'
import {
  ArrowRight, BellRing, BookOpen, CalendarCheck, FileUp, Gavel, Languages, MapPin, MessageSquare, Mic, Search,
  ShieldCheck, UserCheck, Users, Video,
} from 'lucide-react'
import { useScrollScenes } from '../../lib/scroll'
import { CtaBand, FeatureGrid, Points, Rail, ScrollHero, ScrubHead, ScrubText, Tilt } from '../../components/landing/Motion'

const FAQ = [
  ['Is it free to use?', 'Creating an account, searching for lawyers and reading the legal guides is free. Each lawyer sets their own consultation fee, shown on their profile before you contact them.'],
  ['How do I know a lawyer is genuine?', 'Every profile shows the State Bar Council and enrolment details. Verified profiles carry a check mark. You can also read reviews from other clients.'],
  ['Can I talk in Tamil or Hindi?', 'Yes. You can type or send voice notes in your language, and the assistant replies in the same language. Lawyers list the languages they speak.'],
  ['What if my lawyer is in court when I call?', "Their assistant answers. It can tell you your next hearing, book a time to talk, or pass on an urgent message - and the lawyer sees everything."],
  ['Can I move to someone else in the office?', 'Yes. From My lawyers choose “Ask to switch” - to another lawyer or the support team. Everything you shared moves with you, so you never have to explain your case again.'],
  ['Is my information private?', 'Your messages, documents and case details are only visible to you and the lawyers you work with. They are encrypted when stored, calls are encrypted while they travel, and Aadhaar numbers in uploaded documents are masked automatically.'],
  ['Is this legal advice?', 'Guides and assistant answers give general information about Indian law. For advice about your own situation, always speak to your lawyer.'],
]

const JOURNEY = [
  ['Describe your problem', 'Pick the area of law - divorce, bail, property, cheque bounce - and tell us your district.', Search],
  ['Choose your advocate', 'Compare experience, courts, languages, fees and reviews. Every profile shows Bar Council enrolment.', UserCheck],
  ['Talk it through', 'Chat, send voice notes or book a call. Share documents securely from your phone.', MessageSquare],
  ['Follow every hearing', 'See the stage, the next date and the court hall. Get a reminder the day before.', Gavel],
  ['Reach the final order', 'Every document, note and update stays with your case, start to finish.', ShieldCheck],
]

export default function ForClients() {
  useScrollScenes()
  return (
    <div className="landing">
      <ScrollHero
        variant="docs"
        eyebrow={<><b>Clients</b>For individuals, families and small businesses</>}
        title={<>The right lawyer. <span className="serif">No more guessing.</span></>}
        lede="Find an advocate in your district who handles exactly your kind of matter, then always know what is happening with your case."
        actions={<>
          <Link to="/lawyers" className="btn btn-primary btn-lg"><Search />Find a lawyer near me</Link>
          <Link to="/signup?role=client" className="btn btn-lg">Create free account</Link>
        </>}
        captions={['FIR', 'Legal notice', 'Next hearing', 'Court order']}
        outro={<>From a pile of papers <span className="serif">to a clear timeline.</span></>}
      />

      <section className="band">
        <div className="container">
          <div className="showcase">
            <div>
              <ScrubHead>
                <span className="kicker">Step 1 · Find</span>
                <h2 className="h2">Lawyers near you, <span className="serif">for your problem.</span></h2>
                <p className="sub">Choose your state and district to see advocates who practise in your local courts - anywhere in India.</p>
              </ScrubHead>
              <Points items={[
                [MapPin, 'By district', 'Every state, union territory and district - from Coimbatore to Kolkata, Mumbai to Madurai.'],
                [Gavel, 'By area of law', 'Divorce, bail, property, cheque bounce, consumer, accident claims and more.'],
                [Languages, 'By language', 'Talk to someone who speaks Tamil, Hindi, Telugu, Malayalam or your language.'],
              ]} />
            </div>
            <Tilt>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Lawyers near you</span></div>
                <div className="mock-body">
                  {[['PR', 'Adv. Priya Raman', 'Family law & divorce · 14 yrs', '★ 4.8'], ['KS', 'Adv. Karthik Subramanian', 'Criminal defence & bail · 12 yrs', '★ 4.7'], ['FB', 'Adv. Fathima Begum', 'Consumer & property · 9 yrs', '★ 4.6']].map(([i, n, h, r]) => (
                    <div key={n} className="m-row"><span className="avatar sm">{i}</span><div><b>{n}</b><div className="tiny muted">{h}</div></div><span className="when">{r}</span></div>
                  ))}
                </div>
              </div>
            </Tilt>
          </div>
        </div>
      </section>

      <section className="band soft">
        <div className="container">
          <div className="showcase flip">
            <Tilt flip>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Messages</span></div>
                <div className="mock-body">
                  <div className="m-bubble c">Madam, we both agree to a divorce. What is the process?</div>
                  <div className="m-bubble a"><small>Adv. Priya Raman</small>For mutual consent, we file a joint petition at the Family Court. I'll explain the two motions when we meet.</div>
                  <div className="m-bubble c">🎙 Voice note · 0:24</div>
                  <div className="m-bubble a"><small>Priya's Assistant</small>Booked! Your call with Adv. Priya Raman is confirmed for Tue, 2 Dec, 4:00 PM.</div>
                </div>
              </div>
            </Tilt>
            <div>
              <ScrubHead>
                <span className="kicker">Step 2 · Connect</span>
                <h2 className="h2">Talk the way <span className="serif">you're comfortable.</span></h2>
                <p className="sub">Send a request describing your problem. Once the lawyer accepts, everything happens in one secure place.</p>
              </ScrubHead>
              <Points items={[
                [MessageSquare, 'Chat & voice notes', 'Speak in your own language - voice notes are written out for your lawyer.'],
                [CalendarCheck, 'Book a meeting', 'Pick a free slot for a phone call, video call or office visit.'],
                [Video, 'Video calls in the app', 'See your lawyer, share your screen, and get a written record of the call in your case.'],
                [Users, 'One history, whoever helps you', 'Switch to another lawyer or the support team - your messages and documents go with you.'],
                [FileUp, 'Share documents safely', 'Upload FIRs, notices or agreements. Important dates are picked out automatically.'],
              ]} />
            </div>
          </div>
        </div>
      </section>

      <section className="band ink">
        <div className="container">
          <div className="showcase">
            <div>
              <ScrubHead>
                <span className="kicker">Step 3 · Track</span>
                <h2 className="h2">See exactly <span className="serif">where your case stands.</span></h2>
                <p className="sub">Every case follows the real Indian court process. You see the current stage, what it means, and what comes next.</p>
              </ScrubHead>
              <Points items={[
                [BellRing, 'Reminders that call you', 'A message or a short call before every hearing, with the court hall and what to carry.'],
                [UserCheck, 'Your to-dos, clearly', 'Know which documents your lawyer needs and by when.'],
                [Mic, 'Ask anytime', 'The assistant answers questions about your case even at midnight.'],
              ]} />
            </div>
            <Tilt>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Cheque bounce complaint</span></div>
                <div className="mock-body">
                  <div className="row between"><b>Stage 4 of 11 · Complaint filed</b><span className="tiny muted">36%</span></div>
                  <div className="m-stage"><span className="done" /><span className="done" /><span className="done" /><span className="done" /><span /><span /><span /></div>
                  <div className="m-row"><Gavel size={16} /><div><b>Sworn statement</b><div className="tiny muted">XVII MM Court, Saidapet · Hall 17</div></div><span className="when">Thu 10:30 AM</span></div>
                  <div className="m-row"><FileUp size={16} /><div><b>Upload the bank return memo</b><div className="tiny muted">Requested by your lawyer</div></div><span className="when">Due Tue</span></div>
                </div>
              </div>
            </Tilt>
          </div>
        </div>
      </section>

      <Rail kicker="Your journey" title={<>From first worry <span className="serif">to final order.</span></>} steps={JOURNEY} />

      <section className="statement">
        <div className="container">
          <ScrubText text="No more chasing your lawyer for updates. No more missed hearings. No more guessing what a court order means." />
        </div>
      </section>

      <section className="band soft">
        <div className="container">
          <ScrubHead>
            <span className="kicker">Benefits</span>
            <h2 className="h2">Less running around. <span className="serif">More peace of mind.</span></h2>
          </ScrubHead>
          <FeatureGrid items={[
            [ShieldCheck, 'Verified advocates', 'Bar Council enrolment on every profile, plus genuine reviews.'],
            [BookOpen, 'Plain-language law', 'Guides on bail, divorce, tenancy, consumer rights and more - updated for BNS, BNSS and BSA.'],
            [Languages, 'Your language', 'Use the app in English, Tamil, Hindi and more. Listen to any answer read aloud.'],
          ]} />
          <ScrubHead>
            <div className="faq">
              {FAQ.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}
            </div>
          </ScrubHead>
        </div>
      </section>

      <CtaBand>
        <h2 className="h2" style={{ margin: '0 auto' }}>Find your lawyer <span className="serif">today.</span></h2>
        <div className="hero-cta">
          <Link to="/lawyers" className="btn btn-primary btn-lg">Browse lawyers <ArrowRight /></Link>
        </div>
      </CtaBand>
    </div>
  )
}
