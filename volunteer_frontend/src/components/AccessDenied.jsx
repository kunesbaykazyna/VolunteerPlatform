import { useApp } from '../context'
import Icon from './Icon'

// Shown when a signed-in user opens a page that is not for their role,
// e.g. a volunteer opens the organizer dashboard. Before, they silently saw the sign-in page.
export default function AccessDenied() {
  const { t, user, navigate } = useApp()
  const home = user?.role === 'volunteer' ? '/projects' : user?.role === 'initiator' ? '/ideas' : '/dashboard'

  return (
    <div className="page">
      <div className="empty-box">
        <Icon name="x" size={32} />
        <h1 className="page-title">{t('access_denied_title')}</h1>
        <p className="notice error">{t('access_denied_text')}</p>
        <button type="button" className="btn btn-primary" onClick={() => navigate(home)}>
          {t('access_denied_back')}
        </button>
      </div>
    </div>
  )
}
