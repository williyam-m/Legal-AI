import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import './styles/base.css'
import './styles/app.css'
import './styles/landing.css'
import './styles/motion.css'
// Early access mode is a build-time flag (kept inline so the unused branch, and its app code, is dropped from the bundle).
const Root = import.meta.env.VITE_EARLY_ACCESS_MODE === 'true' ? lazy(() => import('./EarlyAccessApp')) : lazy(() => import('./FullApp'))

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense fallback={null}>
        <Root />
      </Suspense>
    </BrowserRouter>
  </StrictMode>,
)
