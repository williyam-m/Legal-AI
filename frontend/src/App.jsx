import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import PublicLayout from './components/PublicLayout'
import { Empty, PageLoader } from './components/ui'
import { homeFor, isPractice, useAuth } from './lib/auth'
import { AcceptInvite, SignIn, SignUp } from './pages/public/Auth'
import ForClients from './pages/public/ForClients'
import ForLawyers from './pages/public/ForLawyers'
import Home from './pages/public/Home'
import Directory from './pages/shared/Directory'
import { GuideDetail, GuidesList } from './pages/shared/Guides'
import LawyerProfile from './pages/shared/LawyerProfile'

// Keep practice tools, calling and client pages out of the public landing bundle.
const namedPage = (load, name) => lazy(() => load().then((mod) => ({ default: mod[name] })))
const TaskWorkspace = lazy(() => import('./pages/shared/TaskWorkspace'))
const Shell = lazy(() => import('./components/Shell'))
const loadClientPages = () => import('./pages/client/ClientPages')
const ClientHome = namedPage(loadClientPages, 'ClientHome')
const MyLawyers = namedPage(loadClientPages, 'MyLawyers')
const AssistantSettings = lazy(() => import('./pages/lawyer/AssistantSettings'))
const loadClients = () => import('./pages/lawyer/Clients')
const ClientDetail = namedPage(loadClients, 'ClientDetail')
const ClientsList = namedPage(loadClients, 'ClientsList')
const LawyerHome = lazy(() => import('./pages/lawyer/LawyerHome'))
const Contracts = lazy(() => import('./pages/lawyer/Contracts'))
const Dispatches = lazy(() => import('./pages/lawyer/Dispatches'))
const Workflows = lazy(() => import('./pages/lawyer/Workflows'))
const loadDrafts = () => import('./pages/lawyer/Drafts')
const ClientDrafts = namedPage(loadDrafts, 'ClientDrafts')
const ClientDraftView = namedPage(loadDrafts, 'ClientDraftView')
const DraftEditor = namedPage(loadDrafts, 'DraftEditor')
const DraftsPage = namedPage(loadDrafts, 'DraftsPage')
const NewDraft = namedPage(loadDrafts, 'NewDraft')
const loadLawyerMisc = () => import('./pages/lawyer/LawyerMisc')
const AccountSettings = namedPage(loadLawyerMisc, 'AccountSettings')
const CallsPage = namedPage(loadLawyerMisc, 'CallsPage')
const DocumentsPage = namedPage(loadLawyerMisc, 'DocumentsPage')
const LawyerProfileSettings = namedPage(loadLawyerMisc, 'LawyerProfileSettings')
const Authorities = lazy(() => import('./pages/lawyer/Authorities'))
const Research = lazy(() => import('./pages/lawyer/Research'))
const loadReview = () => import('./pages/lawyer/Review')
const AnalysisView = namedPage(loadReview, 'AnalysisView')
const ReviewPage = namedPage(loadReview, 'ReviewPage')
const Requests = lazy(() => import('./pages/lawyer/Requests'))
const TeamPage = lazy(() => import('./pages/lawyer/Team'))
const CalendarPage = lazy(() => import('./pages/shared/Calendar'))
const CaseDetail = lazy(() => import('./pages/shared/CaseDetail'))
const Cases = lazy(() => import('./pages/shared/Cases'))
const Messages = lazy(() => import('./pages/shared/Messages'))

function RequireRole({ role, children }) {
  const { user, ready, sessionError } = useAuth()
  const location = useLocation()
  if (!ready) return <div className="page"><PageLoader /></div>
  if (!user && sessionError) return (
    <div className="page">
      <Empty title="Couldn’t restore your session"
        action={<button className="btn btn-primary" onClick={() => window.location.reload()}>Try again</button>}>
        {sessionError.message}
      </Empty>
    </div>
  )
  if (!user) return <Navigate to={`/signin?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  if (role === 'lawyer' ? !isPractice(user) : user.role !== role) return <Navigate to={homeFor(user)} replace />
  return <Suspense fallback={<div className="page"><PageLoader /></div>}>{children}</Suspense>
}

function GuestOnly({ children }) {
  const { user, ready } = useAuth()
  if (!ready) return null
  return user ? <Navigate to={homeFor(user)} replace /> : children
}

const NotFound = () => <div className="container" style={{ padding: 80 }}><Empty title="Page not found">The page you're looking for doesn't exist.</Empty></div>

export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route index element={<Home />} />
        <Route path="for-clients" element={<ForClients />} />
        <Route path="for-lawyers" element={<ForLawyers />} />
        <Route path="lawyers" element={<Directory />} />
        <Route path="lawyers/:slug" element={<LawyerProfile />} />
        <Route path="guides" element={<GuidesList />} />
        <Route path="guides/:slug" element={<GuideDetail />} />
      </Route>
      <Route path="signin" element={<GuestOnly><SignIn /></GuestOnly>} />
      <Route path="signup" element={<GuestOnly><SignUp /></GuestOnly>} />
      <Route path="invite/:token" element={<AcceptInvite />} />

      <Route path="lawyer" element={<RequireRole role="lawyer"><Shell /></RequireRole>}>
        <Route index element={<LawyerHome />} />
        <Route path="requests" element={<Requests />} />
        <Route path="clients" element={<ClientsList />} />
        <Route path="clients/:clientId" element={<ClientDetail />} />
        <Route path="team" element={<TeamPage />} />
        <Route path="cases" element={<Cases />} />
        <Route path="cases/:caseId" element={<CaseDetail />} />
        <Route path="tasks" element={<TaskWorkspace />} />
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="messages" element={<Messages />} />
        <Route path="calls" element={<CallsPage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="contracts/:contractId?" element={<Contracts />} />
        <Route path="dispatches" element={<Dispatches />} />
        <Route path="workflows" element={<Workflows />} />
        <Route path="drafts" element={<DraftsPage />} />
        <Route path="drafts/new" element={<NewDraft />} />
        <Route path="drafts/:draftId" element={<DraftEditor />} />
        <Route path="review" element={<ReviewPage />} />
        <Route path="review/:analysisId" element={<AnalysisView />} />
        <Route path="authorities" element={<Authorities />} />
        <Route path="research" element={<Research />} />
        <Route path="assistant" element={<AssistantSettings />} />
        <Route path="guides" element={<GuidesList base="/lawyer/guides" embedded />} />
        <Route path="guides/:slug" element={<GuideDetail base="/lawyer/guides" embedded />} />
        <Route path="profile" element={<LawyerProfileSettings />} />
        <Route path="account" element={<AccountSettings />} />
      </Route>

      <Route path="client" element={<RequireRole role="client"><Shell /></RequireRole>}>
        <Route index element={<ClientHome />} />
        <Route path="find-lawyer" element={<div className="page wide"><Directory basePath="/client/find-lawyer" embedded /></div>} />
        <Route path="find-lawyer/:slug" element={<LawyerProfile backTo="/client/find-lawyer" />} />
        <Route path="lawyers" element={<MyLawyers />} />
        <Route path="cases" element={<Cases />} />
        <Route path="cases/:caseId" element={<CaseDetail />} />
        <Route path="tasks" element={<TaskWorkspace />} />
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="messages" element={<Messages />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="drafts" element={<ClientDrafts />} />
        <Route path="drafts/:draftId" element={<ClientDraftView />} />
        <Route path="guides" element={<GuidesList base="/client/guides" embedded />} />
        <Route path="guides/:slug" element={<GuideDetail base="/client/guides" embedded />} />
        <Route path="settings" element={<AccountSettings />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
