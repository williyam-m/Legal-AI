import App from './App'
import { ToastProvider } from './components/ui'
import { AuthProvider } from './lib/auth'

export default function FullApp() {
  return (
    <ToastProvider>
      <AuthProvider>
        <App />
      </AuthProvider>
    </ToastProvider>
  )
}
