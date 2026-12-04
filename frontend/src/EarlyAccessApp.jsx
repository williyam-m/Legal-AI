import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import PublicLayout from './components/PublicLayout'
import EarlyAccess from './pages/public/EarlyAccess'
import ForClients from './pages/public/ForClients'
import ForLawyers from './pages/public/ForLawyers'
import Home from './pages/public/Home'
import { StaticGuideDetail, StaticGuidesList } from './pages/public/StaticGuides'

/** Any other route lands on the early access page, keeping a lawyer hint for the user type. */
function ToEarlyAccess() {
  const { pathname, search } = useLocation()
  const lawyer = new URLSearchParams(search).get('role') === 'lawyer' || /^\/lawyer(\/|$)/.test(pathname)
  return <Navigate to={lawyer ? '/early-access?role=lawyer' : '/early-access'} replace />
}

/** Old in-app guide links (`/client/guides/...`, `/lawyer/guides/...`) open the public guide. */
function ToPublicGuide() {
  const { pathname } = useLocation()
  return <Navigate to={pathname.replace(/^\/(client|lawyer)/, '')} replace />
}

// Early access mode: only the landing pages, "Know your rights" and the early access page exist.
export default function EarlyAccessApp() {
  return (
    <Routes>
      <Route element={<PublicLayout earlyAccess />}>
        <Route index element={<Home />} />
        <Route path="for-clients" element={<ForClients />} />
        <Route path="for-lawyers" element={<ForLawyers />} />
        <Route path="guides" element={<StaticGuidesList />} />
        <Route path="guides/:slug" element={<StaticGuideDetail />} />
        <Route path="early-access" element={<EarlyAccess />} />
      </Route>
      <Route path="client/guides/*" element={<ToPublicGuide />} />
      <Route path="lawyer/guides/*" element={<ToPublicGuide />} />
      <Route path="*" element={<ToEarlyAccess />} />
    </Routes>
  )
}
