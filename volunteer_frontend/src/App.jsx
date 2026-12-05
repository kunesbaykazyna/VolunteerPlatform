import { useApp } from './context'
import Header from './components/Header'
import Home from './pages/Home'
import Projects from './pages/Projects'
import ProjectDetail from './pages/ProjectDetail'
import Auth from './pages/Auth'
import Dashboard from './pages/Dashboard'
import MyApplications from './pages/MyApplications'
import Profile from './pages/Profile'
import OrganizerPublic from './pages/OrganizerPublic'
import { EmailVerificationPage, ForgotPasswordPage, ResetPasswordPage, VerificationBanner } from './pages/AuthFlows'
import Ideas from './pages/Ideas'
import Admin from './pages/Admin'
import Search from './pages/Search'
import AccessDenied from './components/AccessDenied'

// Page guard: not signed in -> sign-in page; signed in with the wrong role -> clear error
function guard(user, allowed, page) {
  if (!user) return <Auth key="guard" />
  if (!allowed(user.role)) return <AccessDenied />
  return page
}

export default function App() {
  const { path, user, toast } = useApp()
  const route = path.split('?')[0].replace(/\/+$/, '') || '/'
  const query = new URLSearchParams(path.split('?')[1] || '')

  let page
  if (route === '/') page = <Home />
  else if (route === '/ideas') page = <Ideas />
  else if (route === '/search') page = <Search initialQuery={query.get('q') || ''} />
  else if (route === '/admin') page = guard(user, (role) => role === 'admin', <Admin />)
  else if (route === '/my-ideas') page = guard(user, (role) => role === 'initiator', <Ideas mine />)
  else if (route === '/projects') page = <Projects />
  else if (route.startsWith('/projects/')) page = <ProjectDetail key={route} id={route.split('/')[2]} />
  else if (route.startsWith('/organizers/')) page = <OrganizerPublic key={route} id={route.split('/')[2]} />
  else if (route === '/auth') page = <Auth key={path} />
  else if (route === '/verify-email') page = <EmailVerificationPage key={path} query={query} />
  else if (route === '/forgot-password') page = <ForgotPasswordPage />
  else if (route === '/reset-password') page = <ResetPasswordPage key={path} query={query} />
  else if (route === '/dashboard') page = guard(user, (role) => role === 'organizer' || role === 'admin', <Dashboard />)
  else if (route === '/applications') page = guard(user, (role) => role === 'volunteer', <MyApplications />)
  else if (route === '/profile') page = guard(user, () => true, <Profile />)
  else page = <Projects />
  return (
    <>
      <Header />
      {route !== '/verify-email' && <VerificationBanner />}
      <main>{page}</main>
      {toast && <div className={`toast toast-${toast.kind}`} role="status">{toast.text}</div>}
    </>
  )
}
