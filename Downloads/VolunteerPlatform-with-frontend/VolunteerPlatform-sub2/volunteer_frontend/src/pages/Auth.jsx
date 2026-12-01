import { useState } from 'react'
import { useApp } from '../context'
import { errorText } from '../api'
import Icon from '../components/Icon'
import { startVerificationCooldown } from '../authHelpers'

// translation key for each role name
const ROLE_TITLE = { volunteer: 'role_vol_title', organizer: 'role_org_title', initiator: 'role_initiator' }

export default function Auth() {
  const { t, api, login, navigate, showToast, lang } = useApp()
  const startRegister = window.location.hash.includes('tab=register')
  const [tab, setTab] = useState(startRegister ? 'register' : 'login')
  const [role, setRole] = useState('volunteer')
  const [form, setForm] = useState({ full_name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const doLogin = async (email, password) => {
    // send the chosen role too: the backend refuses the login if it does not match the account
    const r = await api.post('/api/login', { email, password_hash: password, role })
    login(r.data.access_token, r.data.user)
    if (!r.data.user.email_verified) {
      startVerificationCooldown(r.data.user.email)
      navigate(`/verify-email?email=${encodeURIComponent(r.data.user.email)}`)
    } else if (r.data.user.role === 'initiator') {
      navigate('/ideas')
    } else {
      navigate(r.data.user.role === 'volunteer' ? '/projects' : '/dashboard')
    }
  }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!form.email || !form.password || (tab === 'register' && !form.full_name)) {
      setError(t('err_fill'))
      return
    }
    setBusy(true)
    try {
      if (tab === 'register') {
        await api.post('/api/register', {
          full_name: form.full_name, email: form.email, password_hash: form.password, role, lang,
        })
        await doLogin(form.email, form.password)
        showToast(t('registered_ok'))
      } else {
        await doLogin(form.email, form.password)
      }
    } catch (err) {
      const detail = err.response?.data?.detail
      if (detail?.code === 'wrong_role') {
        // e.g. "This account is registered as a Volunteer. Choose Volunteer and sign in again."
        setError(t('err_wrong_role', t(ROLE_TITLE[detail.actual_role] || detail.actual_role)))
        return
      }
      if (detail?.code === 'too_many_attempts') {
        setError(t('err_too_many_attempts', detail.retry_after_minutes))
        return
      }
      if (detail === 'already_exists') {
        setError(t('err_email_taken'))
        return
      }
      if (detail === 'account_disabled') {
        setError(t('err_account_disabled'))
        return
      }
      setError(err.response?.status === 401 ? t('err_login') : detail === 'email_delivery_failed' ? t('email_delivery_failed') : errorText(err, t('load_error')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth">
      <div className="auth-intro">
        <span className="brand-mark big"><Icon name="leaf" size={34} /></span>
        <h1 className="auth-headline">{t('auth_headline')}</h1>
        <p className="page-sub">{t('auth_sub')}</p>
      </div>

      <form className="card auth-card" onSubmit={submit} noValidate>
        <div className="tabs">
          <button type="button" className={tab === 'login' ? 'tab active' : 'tab'} onClick={() => { setTab('login'); setError('') }}>{t('tab_login')}</button>
          <button type="button" className={tab === 'register' ? 'tab active' : 'tab'} onClick={() => { setTab('register'); setError('') }}>{t('tab_register')}</button>
        </div>

        <span className="field-label">{tab === 'login' ? t('sign_in_as') : t('i_am')}</span>
        <div className="role-grid">
          <button type="button" className={role === 'volunteer' ? 'role-card active' : 'role-card'} onClick={() => setRole('volunteer')}>
            <Icon name="hand" size={22} />
            <strong>{t('role_vol_title')}</strong>
            <span>{t('role_vol_sub')}</span>
          </button>
          <button type="button" className={role === 'organizer' ? 'role-card active' : 'role-card'} onClick={() => setRole('organizer')}>
            <Icon name="megaphone" size={22} />
            <strong>{t('role_org_title')}</strong>
            <span>{t('role_org_sub')}</span>
          </button>
          <button
            type="button"
            className={role === 'initiator' ? 'role-card active' : 'role-card'}
            onClick={() => setRole('initiator')}
          >
            <Icon name="sparkles" size={20} />
            <strong>{t('role_initiator')}</strong>
            <span>{t('role_initiator_desc')}</span>
          </button>
        </div>

        {tab === 'register' && (
          <label className="field">
            <span className="field-label">{t('full_name')}</span>
            <input value={form.full_name} onChange={set('full_name')} autoComplete="name" />
          </label>
        )}

        <label className="field">
          <span className="field-label">{t('email')}</span>
          <input type="email" value={form.email} onChange={set('email')} autoComplete="email" />
        </label>
        <label className="field">
          <span className="field-label">{t('password')}</span>
          <input type="password" value={form.password} onChange={set('password')} autoComplete={tab === 'login' ? 'current-password' : 'new-password'} />
        </label>
        {tab === 'login' && <a className="link-btn" href="#/forgot-password">{t('forgot_password')}</a>}

        {error && <p className="notice error">{error}</p>}

        <button className="btn btn-primary btn-block btn-lg" disabled={busy}>
          {tab === 'login'
            ? t('login_btn')
            : role === 'volunteer'
              ? t('register_vol')
              : role === 'initiator'
                ? t('role_initiator')
                : t('register_org')}
        </button>
      </form>
    </div>
  )
}