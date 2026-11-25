import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { ToastProvider } from './toast'
import AppShell from './components/AppShell'
import Login from './pages/Login'
import Home from './pages/Home'
import Projects from './pages/Projects'
import Reports from './pages/Reports'
import Report from './pages/Report'
import StressTests from './pages/StressTests'
import SettingsPage from './pages/Settings'
import Analyze from './pages/Analyze'
import Workspace from './workspace/Workspace'
import Mining from './pages/mining/Mining'
import TreeLab from './pages/TreeLab'
import Verify from './pages/Verify'
import FireLab from './pages/special/FireLab'
import PalmLab from './pages/special/PalmLab'
import EcoToggle from './components/EcoToggle'

function Guard({ children }) {
  const { user } = useAuth()
  const loc = useLocation()
  if (user === undefined) return <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}><img src="/brand/mark-mint.png" height="40" style={{ opacity: .6 }} /></div>
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  return children
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <EcoToggle />
        <Routes>
          <Route path="/login" element={<Login mode="login" />} />
          <Route path="/signup" element={<Login mode="signup" />} />
          <Route path="/verify/:rid/:h" element={<Verify />} />
          <Route element={<Guard><AppShell /></Guard>}>
            <Route index element={<Home />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/analyze" element={<Analyze />} />
            <Route path="/analyze/mining" element={<Mining />} />
            <Route path="/analyze/fire" element={<FireLab />} />
            <Route path="/analyze/palm" element={<PalmLab />} />
            <Route path="/analyze/:id" element={<Workspace />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/reports/:id" element={<Report />} />
            <Route path="/stress-tests" element={<StressTests />} />
            <Route path="/trees" element={<TreeLab />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </ToastProvider>
  )
}
