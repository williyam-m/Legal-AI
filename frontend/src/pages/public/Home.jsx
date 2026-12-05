import { Link } from 'react-router-dom'
import {
  ArrowRight, BadgeCheck, Bell, BookOpen, Bot, Briefcase, CalendarCheck, Check, FileSearch, Handshake, Languages,
  Lock, MapPin, MessageSquare, Phone, Scale, Search, ShieldCheck, Smile, Users,
} from 'lucide-react'
import { useScrollScenes } from '../../lib/scroll'
import { CtaBand, FeatureGrid, Points, Rail, ScrollHero, ScrubHead, ScrubText, Ticker, Tilt } from '../../components/landing/Motion'

const TICKER = [
  'Family & divorce', 'Bail & criminal defence', 'Cheque bounce (Section 138)', 'Property & tenancy', 'Consumer complaints',
  'Motor accident claims', 'Labour & wages', 'Cyber fraud', 'Writ petitions', 'RERA & builders', 'Legal notices', 'Arbitration',
]

const FEATURES = [
  [MapPin, 'Lawyers in your district', 'Search any state and district in the country. Filter by area of law, language, experience and fees.'],
  [Briefcase, 'Every stage, explained', 'See each step of your matter - from filing to judgment - with a plain-language note on what happens next.'],
  [CalendarCheck, 'Never miss a date', 'Hearings and appointments land in your calendar, with reminders by message or a quick phone call.'],
  [MessageSquare, 'Chat, voice notes & video calls', 'Message your lawyer, send a voice note in Tamil or Hindi (written out for you), or call - by voice or video, with screen sharing to go through documents together. Every call is transcribed and saved to your case.'],
  [Users, 'Switch without starting over', 'Move to another lawyer or the support team in the same office - your messages, documents and calls go with you.'],
  [Lock, 'Encrypted & private', 'Messages, documents, voice notes, call transcripts and case notes are encrypted when stored, and calls are encrypted in transit.'],
  [FileSearch, 'Documents that read themselves', 'Upload an FIR, a court order or a notice. Key dates, case numbers and amounts are picked out for you.'],
  [BookOpen, 'Know your rights', 'Short, practical guides on Indian law, and an assistant to answer your questions in your language.'],
]

const STEPS = [
  ['Find', 'Search lawyers in your district by area of law, language, experience and fees.', Search],
  ['Connect', 'Send a consultation request. Chat, call or book a meeting once they accept.', Handshake],
  ['Track', 'See your case stage, hearings, documents and to-dos in one place.', Briefcase],
  ['Relax', 'Get reminders before every date, and answers whenever you have a question.', Smile],
]

export default function Home() {
  useScrollScenes()
  return (
    <div className="landing">
      <ScrollHero
        variant="scales"
        eyebrow={<><b>New</b>13 Indian languages, including Tamil, English, Hindi, etc.</>}
        title={<>Legal help that <span className="serif">actually</span> keeps you in the loop.</>}
        lede="Find a trusted advocate in your district, then follow your matter from the first consultation to the final order - hearings, documents, reminders and answers, all in one place."
        actions={<>
          <Link to="/lawyers" className="btn btn-primary btn-lg">Find a lawyer near me <ArrowRight /></Link>
          <Link to="/for-lawyers" className="btn btn-lg">I'm a lawyer</Link>
        </>}
        trust={<>
          <span><MapPin />Every state & district</span>
          <span><BadgeCheck />Bar-enrolled advocates</span>
          <span><Languages />13 Indian languages</span>
          <span><Lock />Encrypted & private</span>
        </>}
        captions={['Verified advocates', 'Hearing reminders', 'Case updates', 'Answers in your language']}
        outro={<>Balanced, clear and <span className="serif">always on your side.</span></>}
      />

      <Ticker items={TICKER} />

      <section className="band demo">
        <div className="container narrow">
          <ScrubHead className="center">
            <span className="kicker">Product demo</span>
            <h2 className="h2">See Legal AI <span className="serif">in action.</span></h2>
          </ScrubHead>
          <div className="video-frame">
            <iframe
              src="https://www.youtube.com/embed/c4YbWMqTW9o?si=TVLPclR7ClCinL3C"
              title="Legal AI product demo"
              loading="lazy"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
              referrerPolicy="strict-origin-when-cross-origin"
              allowFullScreen
            />
          </div>
        </div>
      </section>

      <section className="band">
        <div className="container">
          <ScrubHead className="center">
            <span className="kicker">Two journeys, one platform</span>
            <h2 className="h2">Whichever side of the table <span className="serif">you sit on.</span></h2>
          </ScrubHead>
          <div className="split" data-scrub data-span="0.75">
            <Link to="/for-clients" className="journey">
              <span className="kicker">For people & businesses</span>
              <h3>Need a lawyer?</h3>
              <p className="muted">Find the right advocate, understand your options in plain language, and never miss a hearing again.</p>
              <ul>
                <li><Check />Search by district, area of law and language</li>
                <li><Check />Chat, voice or video call, and share documents securely</li>
                <li><Check />See exactly where your case stands</li>
                <li><Check />Reminders before every hearing</li>
              </ul>
              <span className="go">See how it works for clients <ArrowRight /></span>
            </Link>
            <Link to="/for-lawyers" className="journey dark">
              <span className="kicker" style={{ color: 'inherit', opacity: 0.6 }}>For advocates & firms</span>
              <h3>Run your practice</h3>
              <p className="muted">Clients, cases, hearings and calendar in one workspace - with an assistant that covers for you when you're in court.</p>
              <ul>
                <li><Check />Your assistant answers chats & calls</li>
                <li><Check />Hand clients to your team with full context</li>
                <li><Check />Automatic hearing & deadline reminders</li>
                <li><Check />Case memory that never forgets a detail</li>
                <li><Check />Google Calendar sync</li>
              </ul>
              <span className="go">See how it works for lawyers <ArrowRight /></span>
            </Link>
          </div>
        </div>
      </section>

      <section className="statement">
        <div className="container">
          <ScrubText text="Most people meet the legal system at the worst moment of their lives. Legal AI makes sure they never face it alone, confused or out of the loop." />
        </div>
      </section>

      <section className="band soft">
        <div className="container">
          <ScrubHead>
            <span className="kicker">Built for India</span>
            <h2 className="h2">From the Magistrate's court to the High Court, <span className="serif">one clear path.</span></h2>
            <p className="sub">Legal AI understands how Indian cases actually move - FIRs and bail, Section 138 complaints, mutual consent divorce, consumer commissions, MACT claims and more - including the new BNS, BNSS and BSA.</p>
          </ScrubHead>
          <FeatureGrid items={FEATURES} />
        </div>
      </section>

      <section className="band ink">
        <div className="container">
          <div className="showcase">
            <div>
              <ScrubHead>
                <span className="kicker">The assistant</span>
                <h2 className="h2">When your lawyer is in court, <span className="serif">someone still picks up.</span></h2>
                <p className="sub">Each lawyer has a personal assistant that answers messages and calls when they are busy - sharing hearing dates, booking appointments and passing on anything urgent, exactly the way the lawyer set it up.</p>
              </ScrubHead>
              <Points items={[
                [Phone, 'Answers calls and chats', 'Speaks English, Tamil and Hindi. Knows your case, never guesses.'],
                [Bell, 'Reminds you before every hearing', 'A call or message a day before, with the court hall and what to carry.'],
                [ShieldCheck, 'Flags emergencies instantly', 'Arrests, police visits and deadlines go straight to your lawyer.'],
              ]} />
            </div>
            <Tilt>
              <div className="mock">
                <div className="mock-head"><i /><i /><i /><span>Adv. Karthik Subramanian</span></div>
                <div className="mock-body">
                  <div className="m-bubble c">Sir, when is my next hearing?</div>
                  <div className="m-bubble a"><small>Karthik's Assistant</small>Your next hearing in “Ravi Kumar v. Suresh Traders” is on Thu, 4 Dec at 10:30 AM, XVII Metropolitan Magistrate Court, Saidapet, Court Hall 17.</div>
                  <div className="m-bubble a"><small>Karthik's Assistant</small>Please be there by 10:00 AM with a photo ID. Shall I remind you the day before?</div>
                  <div className="m-bubble c">Yes please. Also can I meet sir on Friday evening?</div>
                  <div className="m-bubble a"><small>Karthik's Assistant</small>Adv. Karthik is free at 4:00 PM or 5:30 PM on Friday. Which one works for you?</div>
                </div>
              </div>
            </Tilt>
          </div>
        </div>
      </section>

      <Rail kicker="How it works" title={<>Four steps from worry <span className="serif">to clarity.</span></>} steps={STEPS} />

      <CtaBand className="soft">
        <Scale size={36} className="cta-icon" />
        <h2 className="h2" style={{ margin: '0 auto' }}>Justice is easier when you are <span className="serif">not alone.</span></h2>
        <div className="hero-cta">
          <Link to="/signup" className="btn btn-primary btn-lg">Create a free account <ArrowRight /></Link>
          <Link to="/guides" className="btn btn-lg"><Bot />Ask a legal question</Link>
        </div>
      </CtaBand>
    </div>
  )
}
