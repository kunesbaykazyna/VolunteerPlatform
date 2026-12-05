import { useEffect, useState } from 'react'
import { useApp } from '../context'
import { categoryLabel } from '../categoryLabel'
import Icon from '../components/Icon'

// Global search: one box, three kinds of results (projects, ideas, organizations).
// The search itself runs on the server: GET /api/search?q=...
const TYPES = ['all', 'projects', 'ideas', 'organizations']

function Highlight({ text, query }) {
  if (!text) return null
  const q = query.trim()
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1
  if (i < 0) return text
  return (
    <>
      {text.slice(0, i)}
      <mark className="search-mark">{text.slice(i, i + q.length)}</mark>
      {text.slice(i + q.length)}
    </>
  )
}

function snippet(text, query, size = 140) {
  if (!text) return ''
  const i = text.toLowerCase().indexOf(query.trim().toLowerCase())
  if (i < 0 || text.length <= size) return text.length > size ? `${text.slice(0, size)}…` : text
  const start = Math.max(0, i - 40)
  return `${start > 0 ? '…' : ''}${text.slice(start, start + size)}${start + size < text.length ? '…' : ''}`
}

export default function Search({ initialQuery = '' }) {
  const { t, api, fmtDate, navigate } = useApp()
  const [q, setQ] = useState(initialQuery)
  const [type, setType] = useState('all')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    const text = q.trim()
    if (text.length < 2) { setData(null); return undefined }
    const id = setTimeout(async () => {
      setLoading(true)
      try {
        const { data: res } = await api.get('/api/search', { params: { q: text, limit: 12 } })
        setData(res)
      } catch {
        setData({ projects: [], ideas: [], organizations: [], total: 0 })
      } finally {
        setLoading(false)
      }
    }, 250) // wait until the user stops typing
    return () => clearTimeout(id)
  }, [q, api])

  // keep the query in the address so the result page can be shared or reloaded
  useEffect(() => {
    const text = q.trim()
    const target = text ? `/search?q=${encodeURIComponent(text)}` : '/search'
    if (window.location.hash.slice(1) !== target) window.history.replaceState(null, '', `#${target}`)
  }, [q])

  const count = (k) => (data ? data[k].length : 0)
  const show = (k) => type === 'all' || type === k
  const empty = data && data.total === 0

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('search_title')}</h1>
          <p className="page-sub">{t('search_sub')}</p>
        </div>
      </div>

      <label className="search search-big">
        <Icon name="search" />
        <input type="search" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('search_global_ph')} />
      </label>

      <div className="chips search-types">
        {TYPES.map((k) => (
          <button key={k} type="button" className={type === k ? 'chip active' : 'chip'} onClick={() => setType(k)}>
            {t(`search_type_${k}`)}
            {data && k !== 'all' && <span className="search-count">{count(k)}</span>}
            {data && k === 'all' && <span className="search-count">{data.total}</span>}
          </button>
        ))}
      </div>

      {q.trim().length < 2 && <p className="muted">{t('search_hint')}</p>}
      {loading && !data && <p className="muted">{t('loading')}</p>}
      {empty && <div className="empty-box card"><h3>{t('search_nothing')}</h3><p className="muted small">{t('search_nothing_sub')}</p></div>}

      {data && !empty && (
        <div className="search-results">
          {show('projects') && count('projects') > 0 && (
            <section>
              <h2 className="section-title">{t('search_type_projects')} <span className="muted">· {count('projects')}</span></h2>
              <div className="search-list">
                {data.projects.map((p) => (
                  <a key={p.project_id} href={`#/projects/${p.project_id}`} className="card search-item">
                    <div className="search-item-top">
                      <span className="chip-tag">{categoryLabel(t, p.category)}</span>
                      <span className="muted small">{p.organizer_name}</span>
                    </div>
                    <h3 className="card-title"><Highlight text={p.title} query={q} /></h3>
                    <p className="card-desc"><Highlight text={snippet(p.description, q)} query={q} /></p>
                    <p className="muted small"><Icon name="calendar" size={14} /> {fmtDate(p.start_datetime)}{p.city ? ` · ${p.city}` : ''}</p>
                  </a>
                ))}
              </div>
            </section>
          )}

          {show('ideas') && count('ideas') > 0 && (
            <section>
              <h2 className="section-title">{t('search_type_ideas')} <span className="muted">· {count('ideas')}</span></h2>
              <div className="search-list">
                {data.ideas.map((i) => (
                  <a key={i.idea_id} href="#/ideas" className="card search-item">
                    <div className="search-item-top">
                      <span className="chip-tag">{categoryLabel(t, i.category)}</span>
                      <span className="muted small">▲ {i.votes_count} · {t(`admin_ist_${i.status}`)}</span>
                    </div>
                    <h3 className="card-title"><Highlight text={i.title} query={q} /></h3>
                    <p className="card-desc"><Highlight text={snippet(i.description, q)} query={q} /></p>
                    <p className="muted small">{i.author_name}{i.city ? ` · ${i.city}` : ''}</p>
                  </a>
                ))}
              </div>
            </section>
          )}

          {show('organizations') && count('organizations') > 0 && (
            <section>
              <h2 className="section-title">{t('search_type_organizations')} <span className="muted">· {count('organizations')}</span></h2>
              <div className="search-list">
                {data.organizations.map((o) => (
                  <a
                    key={o.organization_id}
                    href={o.organizer_id ? `#/organizers/${o.organizer_id}` : undefined}
                    className="card search-item"
                    onClick={(e) => { if (!o.organizer_id) e.preventDefault() }}
                  >
                    <div className="search-item-top">
                      <span className="chip-tag">{t('search_org_badge')}</span>
                      <span className="muted small">{t('search_org_projects', o.projects_count)}</span>
                    </div>
                    <h3 className="card-title"><Highlight text={o.company_name} query={q} /></h3>
                    {o.description && <p className="card-desc"><Highlight text={snippet(o.description, q)} query={q} /></p>}
                    {o.website && <p className="muted small">{o.website}</p>}
                  </a>
                ))}
              </div>
            </section>
          )}

          {type !== 'all' && count(type) === 0 && (
            <p className="muted">
              {t('search_nothing_type')}{' '}
              <button type="button" className="link-btn" onClick={() => setType('all')}>{t('search_show_all')}</button>
            </p>
          )}
        </div>
      )}
      <p className="muted small search-foot">
        {t('search_projects_filters')}{' '}
        <button type="button" className="link-btn" onClick={() => navigate('/projects')}>{t('nav_projects')}</button>
      </p>
    </div>
  )
}
