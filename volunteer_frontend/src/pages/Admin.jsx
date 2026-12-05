import { useCallback, useEffect, useState } from 'react'
import { useApp } from '../context'
import { CATEGORIES } from '../i18n'
import { categoryLabel } from '../categoryLabel'
import Icon from '../components/Icon'

// Admin Panel: only users with role "admin" can open it (App.jsx guard),
// and every /api/admin request is checked again on the server (require_admin).

const ROLES = ['volunteer', 'organizer', 'initiator', 'admin']
const PROJECT_STATUSES = ['draft', 'open', 'full', 'completed', 'cancelled']
const IDEA_STATUSES = ['open', 'adopted', 'rejected']
const ORG_STATUSES = ['pending', 'approved', 'rejected']
const TABS = ['users', 'projects', 'ideas', 'organizations']

function errorText(t, err, fallback) {
  const detail = err?.response?.data?.detail
  if (detail === 'user_has_projects') return t('admin_err_has_projects')
  if (detail === 'already_exists') return t('err_email_taken')
  if (detail === 'weak_password') return t('password_weak')
  if (detail === 'admin_only') return t('admin_err_forbidden')
  return typeof detail === 'string' ? detail : fallback
}

function Modal({ title, onClose, onSubmit, children, submitLabel, danger }) {
  const { t } = useApp()
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="modal card" onSubmit={(e) => { e.preventDefault(); onSubmit() }}>
        <div className="modal-head">
          <h2 className="section-title">{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('cancel')}><Icon name="x" /></button>
        </div>
        {children}
        <div className="modal-actions">
          <button type="button" className="btn btn-outline" onClick={onClose}>{t('cancel')}</button>
          <button className={danger ? 'btn btn-danger' : 'btn btn-primary'}>{submitLabel}</button>
        </div>
      </form>
    </div>
  )
}

function Field({ label, children }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
    </label>
  )
}

function UserForm({ initial, onClose, onSaved }) {
  const { t, api, showToast } = useApp()
  const isNew = !initial
  const [form, setForm] = useState(initial || { full_name: '', email: '', password: '', role: 'volunteer', is_active: true, email_verified: true })
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit() {
    try {
      if (isNew) {
        await api.post('/api/admin/users', { full_name: form.full_name, email: form.email, password: form.password, role: form.role })
        showToast(t('admin_created'))
      } else {
        await api.put(`/api/admin/users/${initial.user_id}`, {
          full_name: form.full_name, role: form.role, is_active: form.is_active, email_verified: form.email_verified,
        })
        showToast(t('admin_saved'))
      }
      onSaved()
    } catch (err) {
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  return (
    <Modal title={isNew ? t('admin_add_user') : t('admin_edit_user')} onClose={onClose} onSubmit={submit} submitLabel={isNew ? t('admin_create') : t('save')}>
      <div className="profile-form">
        <Field label={t('full_name')}><input value={form.full_name} onChange={set('full_name')} required /></Field>
        {isNew ? (
          <>
            <Field label={t('email')}><input type="email" value={form.email} onChange={set('email')} required /></Field>
            <Field label={t('password')}>
              <input type="password" value={form.password} onChange={set('password')} minLength={8} required autoComplete="new-password" />
              <span className="password-strength">{t('password_requirements')}</span>
            </Field>
          </>
        ) : (
          <p className="muted small">{initial.email}</p>
        )}
        <Field label={t('admin_col_role')}>
          <select value={form.role} onChange={set('role')}>
            {ROLES.map((r) => <option key={r} value={r}>{t(`role_${r}`)}</option>)}
          </select>
        </Field>
        {!isNew && (
          <>
            <label className="filter-checkbox"><input type="checkbox" checked={form.is_active} onChange={set('is_active')} /> {t('admin_account_active')}</label>
            <label className="filter-checkbox"><input type="checkbox" checked={form.email_verified} onChange={set('email_verified')} /> {t('admin_email_verified')}</label>
          </>
        )}
      </div>
    </Modal>
  )
}

function ProjectForm({ initial, onClose, onSaved }) {
  const { t, api, showToast } = useApp()
  const [form, setForm] = useState({ ...initial })
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  async function submit() {
    try {
      await api.put(`/api/admin/projects/${initial.project_id}`, {
        title: form.title, city: form.city || '', category: form.category, status: form.status, max_capacity: Number(form.max_capacity),
      })
      showToast(t('admin_saved'))
      onSaved()
    } catch (err) {
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  return (
    <Modal title={t('admin_edit_project')} onClose={onClose} onSubmit={submit} submitLabel={t('save')}>
      <div className="profile-form">
        <Field label={t('admin_col_title')}><input value={form.title} onChange={set('title')} required /></Field>
        <Field label={t('admin_col_city')}><input value={form.city || ''} onChange={set('city')} required /></Field>
        <Field label={t('admin_col_category')}>
          <select value={form.category} onChange={set('category')}>
            {[...new Set([...CATEGORIES, form.category])].map((c) => <option key={c} value={c}>{categoryLabel(t, c)}</option>)}
          </select>
        </Field>
        <Field label={t('admin_col_status')}>
          <select value={form.status} onChange={set('status')}>
            {PROJECT_STATUSES.map((s) => <option key={s} value={s}>{t(`admin_pst_${s}`)}</option>)}
          </select>
        </Field>
        <Field label={t('admin_col_capacity')}><input type="number" min={1} value={form.max_capacity} onChange={set('max_capacity')} required /></Field>
      </div>
    </Modal>
  )
}

function IdeaForm({ initial, onClose, onSaved }) {
  const { t, api, showToast } = useApp()
  const [form, setForm] = useState({ title: initial.title, status: initial.status, rejection_reason: initial.rejection_reason || '' })
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  async function submit() {
    try {
      await api.put(`/api/admin/ideas/${initial.idea_id}`, form)
      showToast(t('admin_saved'))
      onSaved()
    } catch (err) {
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  return (
    <Modal title={t('admin_edit_idea')} onClose={onClose} onSubmit={submit} submitLabel={t('save')}>
      <div className="profile-form">
        <Field label={t('admin_col_title')}><input value={form.title} onChange={set('title')} required /></Field>
        <Field label={t('admin_col_status')}>
          <select value={form.status} onChange={set('status')}>
            {IDEA_STATUSES.map((s) => <option key={s} value={s}>{t(`admin_ist_${s}`)}</option>)}
          </select>
        </Field>
        {form.status === 'rejected' && (
          <Field label={t('admin_rejection_reason')}><textarea rows={3} value={form.rejection_reason} onChange={set('rejection_reason')} /></Field>
        )}
      </div>
    </Modal>
  )
}

function OrganizationForm({ initial, rejecting, onClose, onSaved }) {
  const { t, api, showToast } = useApp()
  const [form, setForm] = useState({
    company_name: initial.company_name || '',
    website: initial.website || '',
    description: initial.description || '',
    verification_status: rejecting ? 'rejected' : initial.verification_status,
    verification_note: initial.verification_note || '',
  })
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  async function submit() {
    try {
      await api.put(`/api/admin/organizations/${initial.organization_id}`, form)
      showToast(t('admin_saved'))
      onSaved()
    } catch (err) {
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  return (
    <Modal
      title={rejecting ? t('admin_org_reject_title') : t('admin_edit_org')}
      onClose={onClose}
      onSubmit={submit}
      submitLabel={rejecting ? t('admin_org_reject') : t('save')}
      danger={rejecting}
    >
      <div className="profile-form">
        {rejecting ? (
          <p><strong>{initial.company_name}</strong></p>
        ) : (
          <>
            <Field label={t('admin_col_company')}><input value={form.company_name} onChange={set('company_name')} required /></Field>
            <Field label={t('admin_col_website')}><input value={form.website} onChange={set('website')} placeholder="https://" /></Field>
            <Field label={t('admin_col_description')}><textarea rows={3} value={form.description} onChange={set('description')} /></Field>
            <Field label={t('admin_col_status')}>
              <select value={form.verification_status} onChange={set('verification_status')}>
                {ORG_STATUSES.map((st) => <option key={st} value={st}>{t(`admin_ost_${st}`)}</option>)}
              </select>
            </Field>
          </>
        )}
        {(rejecting || form.verification_status === 'rejected') && (
          <Field label={t('admin_org_note')}>
            <textarea rows={3} value={form.verification_note} onChange={set('verification_note')} placeholder={t('admin_org_note_ph')} />
          </Field>
        )}
      </div>
    </Modal>
  )
}

export default function Admin() {
  const { t, api, user, fmtDate, showToast } = useApp()
  const [tab, setTab] = useState('users')
  const [stats, setStats] = useState(null)
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [q, setQ] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [orgFilter, setOrgFilter] = useState('')
  const [editing, setEditing] = useState(null) // { kind, item } ; item null = create
  const [deleting, setDeleting] = useState(null) // { kind, item }

  const loadStats = useCallback(() => {
    api.get('/api/admin/stats').then((r) => setStats(r.data)).catch(() => setStats(null))
  }, [api])

  const loadRows = useCallback(async () => {
    setLoading(true)
    try {
      const params = { q: q.trim() || undefined }
      if (tab === 'users' && roleFilter) params.role = roleFilter
      if (tab === 'organizations' && orgFilter) params.status = orgFilter
      const { data } = await api.get(`/api/admin/${tab}`, { params })
      setRows(Array.isArray(data) ? data : [])
    } catch (err) {
      setRows([])
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    } finally {
      setLoading(false)
    }
  }, [api, tab, q, roleFilter, orgFilter, showToast, t])

  useEffect(() => { loadStats() }, [loadStats])
  useEffect(() => {
    const id = setTimeout(loadRows, 250) // small delay so the search does not fire on every key press
    return () => clearTimeout(id)
  }, [loadRows])

  const refresh = () => { setEditing(null); setDeleting(null); loadRows(); loadStats() }

  async function confirmDelete() {
    const { kind, item } = deleting
    const id = item.user_id ?? item.project_id ?? item.idea_id ?? item.organization_id
    try {
      await api.delete(`/api/admin/${kind}/${id}`)
      showToast(t('admin_deleted'))
      refresh()
    } catch (err) {
      setDeleting(null)
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  const switchTab = (next) => { setTab(next); setQ(''); setRoleFilter(''); setOrgFilter(''); setRows([]) }

  async function approveOrg(org) {
    try {
      await api.put(`/api/admin/organizations/${org.organization_id}`, { verification_status: 'approved', verification_note: '' })
      showToast(t('admin_org_approved_toast'))
      refresh()
    } catch (err) {
      showToast(errorText(t, err, t('admin_err_generic')), 'error')
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('admin_title')}</h1>
          <p className="page-sub">{t('admin_sub')}</p>
        </div>
      </div>

      {stats && (
        <div className="admin-stats">
          <div className="stat"><strong>{stats.users_total}</strong><span>{t('admin_users')}</span></div>
          <div className="stat"><strong>{stats.projects}</strong><span>{t('admin_projects')}</span></div>
          <div className="stat"><strong>{stats.ideas}</strong><span>{t('admin_ideas')}</span></div>
          <div className="stat"><strong>{stats.applications}</strong><span>{t('admin_applications')}</span></div>
          <div className={stats.organizations_pending ? 'stat stat-accent' : 'stat'}>
            <strong>{stats.organizations}</strong>
            <span>{t('admin_organizations')}{stats.organizations_pending ? ` · ${t('admin_org_pending_count', stats.organizations_pending)}` : ''}</span>
          </div>
          <div className="stat"><strong>{stats.certificates}</strong><span>{t('admin_certificates')}</span></div>
        </div>
      )}

      <div className="admin-tabs" role="tablist">
        {TABS.map((k) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? 'tab active' : 'tab'} onClick={() => switchTab(k)}>
            {t(`admin_${k}`)}
            {k === 'organizations' && stats?.organizations_pending > 0 && <span className="admin-tab-badge">{stats.organizations_pending}</span>}
          </button>
        ))}
      </div>

      <div className="admin-toolbar">
        <label className="search">
          <Icon name="search" />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t(`admin_search_${tab}`)} />
        </label>
        {tab === 'users' && (
          <>
            <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} aria-label={t('admin_col_role')}>
              <option value="">{t('admin_all_roles')}</option>
              {ROLES.map((r) => <option key={r} value={r}>{t(`role_${r}`)}</option>)}
            </select>
            <button type="button" className="btn btn-primary" onClick={() => setEditing({ kind: 'users', item: null })}>
              + {t('admin_add_user')}
            </button>
          </>
        )}
        {tab === 'organizations' && (
          <select value={orgFilter} onChange={(e) => setOrgFilter(e.target.value)} aria-label={t('admin_col_status')}>
            <option value="">{t('admin_all_statuses')}</option>
            {ORG_STATUSES.map((st) => <option key={st} value={st}>{t(`admin_ost_${st}`)}</option>)}
          </select>
        )}
      </div>

      <div className="card admin-table-wrap">
        {loading ? (
          <p className="muted admin-empty">{t('loading')}</p>
        ) : rows.length === 0 ? (
          <p className="muted admin-empty">{t('admin_empty')}</p>
        ) : (
          <table className="admin-table">
            <thead>
              {tab === 'users' && (
                <tr><th>{t('admin_col_name')}</th><th>{t('admin_col_email')}</th><th>{t('admin_col_role')}</th><th>{t('admin_col_company')}</th><th>{t('admin_col_status')}</th><th>{t('admin_col_created')}</th><th /></tr>
              )}
              {tab === 'projects' && (
                <tr><th>{t('admin_col_title')}</th><th>{t('admin_col_organizer')}</th><th>{t('admin_col_city')}</th><th>{t('admin_col_category')}</th><th>{t('admin_col_status')}</th><th>{t('admin_col_applications')}</th><th /></tr>
              )}
              {tab === 'organizations' && (
                <tr><th>{t('admin_col_company')}</th><th>{t('admin_col_owner')}</th><th>{t('admin_col_team')}</th><th>{t('admin_col_status')}</th><th>{t('admin_col_created')}</th><th /></tr>
              )}
              {tab === 'ideas' && (
                <tr><th>{t('admin_col_title')}</th><th>{t('admin_col_author')}</th><th>{t('admin_col_city')}</th><th>{t('admin_col_category')}</th><th>{t('admin_col_status')}</th><th>{t('admin_col_votes')}</th><th /></tr>
              )}
            </thead>
            <tbody>
              {tab === 'users' && rows.map((u) => (
                <tr key={u.user_id}>
                  <td><strong>{u.full_name}</strong></td>
                  <td>{u.email}</td>
                  <td><span className="status">{t(`role_${u.role}`)}</span></td>
                  <td>{u.company_name || '—'}</td>
                  <td>
                    <span className={u.is_active ? 'status status-confirmed' : 'status status-cancelled'}>{u.is_active ? t('admin_active') : t('admin_blocked')}</span>
                  </td>
                  <td className="admin-nowrap">{fmtDate(u.created_at)}</td>
                  <td className="admin-actions-cell"><div className="admin-actions">
                    <button type="button" className="btn btn-outline btn-xs" onClick={() => setEditing({ kind: 'users', item: u })}>{t('edit')}</button>
                    {u.user_id !== user?.user_id && (
                      <button type="button" className="btn btn-danger btn-xs" onClick={() => setDeleting({ kind: 'users', item: u })}>{t('delete')}</button>
                    )}
                    </div>
                  </td>
                </tr>
              ))}
              {tab === 'projects' && rows.map((p) => (
                <tr key={p.project_id}>
                  <td><a href={`#/projects/${p.project_id}`}><strong>{p.title}</strong></a></td>
                  <td>{p.company_name || p.organizer_name}</td>
                  <td>{p.city || '—'}</td>
                  <td>{categoryLabel(t, p.category)}</td>
                  <td><span className="status">{t(`admin_pst_${p.status}`)}</span></td>
                  <td>{p.applications} / {p.max_capacity}</td>
                  <td className="admin-actions-cell"><div className="admin-actions">
                    <button type="button" className="btn btn-outline btn-xs" onClick={() => setEditing({ kind: 'projects', item: p })}>{t('edit')}</button>
                    <button type="button" className="btn btn-danger btn-xs" onClick={() => setDeleting({ kind: 'projects', item: p })}>{t('delete')}</button>
                    </div>
                  </td>
                </tr>
              ))}
              {tab === 'ideas' && rows.map((i) => (
                <tr key={i.idea_id}>
                  <td><strong>{i.title}</strong></td>
                  <td>{i.author_name}</td>
                  <td>{i.city}</td>
                  <td>{categoryLabel(t, i.category)}</td>
                  <td><span className={i.status === 'adopted' ? 'status status-confirmed' : i.status === 'rejected' ? 'status status-cancelled' : 'status'}>{t(`admin_ist_${i.status}`)}</span></td>
                  <td>{i.votes_count}</td>
                  <td className="admin-actions-cell"><div className="admin-actions">
                    <button type="button" className="btn btn-outline btn-xs" onClick={() => setEditing({ kind: 'ideas', item: i })}>{t('edit')}</button>
                    <button type="button" className="btn btn-danger btn-xs" onClick={() => setDeleting({ kind: 'ideas', item: i })}>{t('delete')}</button>
                    </div>
                  </td>
                </tr>
              ))}
              {tab === 'organizations' && rows.map((o) => (
                <tr key={o.organization_id}>
                  <td>
                    <strong>{o.company_name}</strong>
                    {o.website && <div className="muted small">{o.website}</div>}
                  </td>
                  <td>{o.owner_name || '—'}{o.owner_email && <div className="muted small">{o.owner_email}</div>}</td>
                  <td className="admin-nowrap">{t('admin_org_team', o.members_count, o.projects_count)}</td>
                  <td>
                    <span className={o.verification_status === 'approved' ? 'status status-confirmed' : o.verification_status === 'rejected' ? 'status status-cancelled' : 'status status-full'}>
                      {t(`admin_ost_${o.verification_status}`)}
                    </span>
                    {o.verification_status === 'rejected' && o.verification_note && <div className="muted small">{o.verification_note}</div>}
                  </td>
                  <td className="admin-nowrap">{fmtDate(o.created_at)}</td>
                  <td className="admin-actions-cell"><div className="admin-actions">
                    {o.verification_status !== 'approved' && (
                      <button type="button" className="btn btn-primary btn-xs" onClick={() => approveOrg(o)}>{t('admin_org_approve')}</button>
                    )}
                    {o.verification_status === 'pending' && (
                      <button type="button" className="btn btn-outline btn-xs" onClick={() => setEditing({ kind: 'organizations', item: o, rejecting: true })}>{t('admin_org_reject')}</button>
                    )}
                    <button type="button" className="btn btn-outline btn-xs" onClick={() => setEditing({ kind: 'organizations', item: o })}>{t('edit')}</button>
                    <button type="button" className="btn btn-danger btn-xs" onClick={() => setDeleting({ kind: 'organizations', item: o })}>{t('delete')}</button>
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {editing?.kind === 'users' && <UserForm initial={editing.item} onClose={() => setEditing(null)} onSaved={refresh} />}
      {editing?.kind === 'projects' && <ProjectForm initial={editing.item} onClose={() => setEditing(null)} onSaved={refresh} />}
      {editing?.kind === 'ideas' && <IdeaForm initial={editing.item} onClose={() => setEditing(null)} onSaved={refresh} />}
      {editing?.kind === 'organizations' && <OrganizationForm initial={editing.item} rejecting={editing.rejecting} onClose={() => setEditing(null)} onSaved={refresh} />}

      {deleting && (
        <Modal title={t('admin_delete_title')} onClose={() => setDeleting(null)} onSubmit={confirmDelete} submitLabel={t('delete')} danger>
          <p>
            <strong>{deleting.item.full_name || deleting.item.title || deleting.item.company_name}</strong>
          </p>
          <p className="muted">{t(`admin_delete_warn_${deleting.kind}`)}</p>
        </Modal>
      )}
    </div>
  )
}
