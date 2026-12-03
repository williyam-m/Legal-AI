import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import PublicLayout from './components/PublicLayout'
import Shell from './components/Shell'
import { Empty, PageLoader } from './components/ui'
import { homeFor, isPractice, useAuth } from './lib/auth'
import { ClientHome, MyLawyers } from './pages/client/ClientPages'
import AssistantSettings from './pages/lawyer/AssistantSettings'
import { ClientDetail, ClientsList } from './pages/lawyer/Clients'
import LawyerHome from './pages/lawyer/LawyerHome'
import { ClientDrafts, ClientDraftView, DraftEditor, DraftsPage, NewDraft } from './pages/lawyer/Drafts'
import { AccountSettings, CallsPage, DocumentsPage, LawyerProfileSettings } from './pages/lawyer/LawyerMisc'
import Research from './pages/lawyer/Research'
import { AnalysisView, ReviewPage } from './pages/lawyer/Review'
import Requests from './pages/lawyer/Requests'
import TeamPage from './pages/lawyer/Team'
import { AcceptInvite, SignIn, SignUp } from './pages/public/Auth'
import ForClients from './pages/public/ForClients'
import ForLawyers from './pages/public/ForLawyers'
import Home from './pages/public/Home'
import CalendarPage from './pages/shared/Calendar'
import CaseDetail from './pages/shared/CaseDetail'
import Cases from './pages/shared/Cases'
import Directory from './pages/shared/Directory'
import { GuideDetail, GuidesList } from './pages/shared/Guides'
import LawyerProfile from './pages/shared/LawyerProfile'
import Messages from './pages/shared/Messages'

function RequireRole({ role, children }) {
  const { user, ready } = useAuth()
  const location = useLocation()
  if (!ready) return <div className="page"><PageLoader /></div>
  if (!user) return <Navigate to={`/signin?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  if (role === 'lawyer' ? !isPractice(user) : user.role !== role) return <Navigate to={homeFor(user)} replace />
  return children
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
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="messages" element={<Messages />} />
        <Route path="calls" element={<CallsPage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="drafts" element={<DraftsPage />} />
        <Route path="drafts/new" element={<NewDraft />} />
        <Route path="drafts/:draftId" element={<DraftEditor />} />
        <Route path="review" element={<ReviewPage />} />
        <Route path="review/:analysisId" element={<AnalysisView />} />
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
