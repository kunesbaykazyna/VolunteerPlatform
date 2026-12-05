import { useEffect, useState } from 'react'
import api, { errorText } from '../api'
import { useApp } from '../context'

const CATEGORIES = ['All', 'Environment', 'Social', 'Education', 'Health', 'General']

const EMPTY_IDEA_FORM = {
  title: '',
  description: '',
  category: 'Environment',
  city: 'Almaty',
  suggested_capacity: 10,
}

const EMPTY_ADOPT_FORM = {
  address: '',
  city: 'Almaty',
  category: 'Environment',
  start_datetime: '2026-12-15T10:00',
  end_datetime: '2026-12-15T14:00',
  max_capacity: 10,
}

// mine = the initiator's own "My ideas" page (same board, only their ideas plus a summary)
export default function Ideas({ mine = false }) {
  const { user, navigate, showToast, t } = useApp()

  const [ideas, setIdeas] = useState([])
  const [loading, setLoading] = useState(true)
  const [category, setCategory] = useState('All')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState('votes')

  const [formOpen, setFormOpen] = useState(false)
  const [editingIdea, setEditingIdea] = useState(null)
  const [ideaForm, setIdeaForm] = useState(EMPTY_IDEA_FORM)
  const [submitting, setSubmitting] = useState(false)

  const [adoptingIdea, setAdoptingIdea] = useState(null)
  const [adoptForm, setAdoptForm] = useState(EMPTY_ADOPT_FORM)
  const [adopting, setAdopting] = useState(false)

  async function loadIdeas() {
    setLoading(true)
    try {
      const params = { sort }
      if (category && category !== 'All') params.category = category
      if (status) params.status = status
      const { data } = await api.get('/api/ideas', { params })
      const list = Array.isArray(data) ? data : []
      setIdeas(mine && user ? list.filter((idea) => idea.author_id === user.user_id) : list)
    } catch (err) {
      showToast(errorText(err, t('ideas_err_load')), 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadIdeas()
  }, [category, status, sort, mine])

  function openCreateModal() {
    if (!user) {
      navigate('/auth')
      return
    }
    setEditingIdea(null)
    setIdeaForm(EMPTY_IDEA_FORM)
    setFormOpen(true)
  }

  function openEditModal(idea) {
    setEditingIdea(idea)
    setIdeaForm({
      title: idea.title || '',
      description: idea.description || '',
      category: idea.category || 'General',
      city: idea.city || 'Almaty',
      suggested_capacity: idea.suggested_capacity || 10,
    })
    setFormOpen(true)
  }

  async function handleSaveIdea(e) {
    e.preventDefault()
    setSubmitting(true)
    try {
      const payload = {
        ...ideaForm,
        suggested_capacity: Number(ideaForm.suggested_capacity) || 1,
      }
      if (editingIdea) {
        await api.patch(`/api/ideas/${editingIdea.idea_id}`, payload)
        showToast(t('ideas_toast_updated'))
      } else {
        await api.post('/api/ideas', payload)
        showToast(t('ideas_toast_created'))
      }
      setFormOpen(false)
      setEditingIdea(null)
      await loadIdeas()
    } catch (err) {
      showToast(errorText(err, t('ideas_err_save')), 'error')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteIdea(ideaId) {
    try {
      await api.delete(`/api/ideas/${ideaId}`)
      showToast(t('ideas_toast_deleted'))
      await loadIdeas()
    } catch (err) {
      showToast(errorText(err, t('ideas_err_delete')), 'error')
    }
  }

  async function handleToggleVote(ideaId) {
    if (!user) {
      navigate('/auth')
      return
    }
    try {
      const { data } = await api.post(`/api/ideas/${ideaId}/vote`)
      setIdeas((prev) =>
        prev.map((item) =>
          item.idea_id === ideaId ? { ...item, votes_count: data.votes_count } : item
        )
      )
      showToast(data.voted ? t('ideas_toast_vote_added') : t('ideas_toast_vote_removed'))
    } catch (err) {
      showToast(errorText(err, t('ideas_err_vote')), 'error')
    }
  }

  function openAdoptModal(idea) {
    setAdoptingIdea(idea)
    setAdoptForm({
      address: '',
      city: idea.city || 'Almaty',
      category: idea.category || 'General',
      start_datetime: '2026-12-15T10:00',
      end_datetime: '2026-12-15T14:00',
      max_capacity: idea.suggested_capacity || 10,
    })
  }

  async function handleAdoptIdea(e) {
    e.preventDefault()
    if (!adoptingIdea) return
    setAdopting(true)
    try {
      const { data } = await api.post(`/api/ideas/${adoptingIdea.idea_id}/adopt`, {
        ...adoptForm,
        max_capacity: Number(adoptForm.max_capacity) || 1,
      })
      showToast(`${t('ideas_toast_adopted')} (#${data.project_id})!`)
      setAdoptingIdea(null)
      await loadIdeas()
    } catch (err) {
      showToast(errorText(err, t('ideas_err_adopt')), 'error')
    } finally {
      setAdopting(false)
    }
  }

  const canAdopt = user && (user.role === 'organizer' || user.role === 'admin')
  // Only initiators propose ideas. Guests see the button and are sent to sign in.
  const canSubmit = !user || user.role === 'initiator'
  const totalVotes = ideas.reduce((sum, idea) => sum + (Number(idea.votes_count) || 0), 0)
  const adoptedCount = ideas.filter((idea) => idea.status === 'adopted').length

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">{mine ? t('my_ideas_title') : t('ideas_title')}</h1>
          <p className="page-sub">{mine ? t('my_ideas_sub') : t('ideas_sub')}</p>
        </div>
        {canSubmit && (
          <button type="button" className="btn btn-primary" onClick={openCreateModal}>
            {t('ideas_submit_btn')}
          </button>
        )}
      </div>

      {user && !canSubmit && <p className="notice">{t('ideas_only_initiators')}</p>}

      {mine && !loading && (
        <div className="stats" style={{ marginBottom: 24 }}>
          <div className="stat"><strong>{ideas.length}</strong><span>{t('my_ideas_total')}</span></div>
          <div className="stat"><strong>{totalVotes}</strong><span>{t('my_ideas_votes')}</span></div>
          <div className="stat"><strong>{adoptedCount}</strong><span>{t('my_ideas_adopted')}</span></div>
        </div>
      )}

      <div className="chips">
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            className={`chip ${category === cat ? 'active' : ''}`}
            onClick={() => setCategory(cat)}
          >
            {t(`cat_${cat}`)}
          </button>
        ))}
      </div>

      <div className="project-filters">
        <label className="filter-field">
          <span>{t('ideas_status_label')}</span>
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t('ideas_status_all')}</option>
            <option value="open">{t('ideas_status_open')}</option>
            <option value="adopted">{t('ideas_status_adopted')}</option>
          </select>
        </label>

        <label className="filter-field">
          <span>{t('ideas_sort_label')}</span>
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="votes">{t('ideas_sort_votes')}</option>
            <option value="newest">{t('ideas_sort_newest')}</option>
          </select>
        </label>
      </div>

      {loading ? (
        <p className="muted results-count">{t('ideas_loading')}</p>
      ) : ideas.length === 0 ? (
        <div className="empty">
          <div className="empty-box card">
            <h3>{mine ? t('my_ideas_empty') : t('ideas_empty_title')}</h3>
            {canSubmit && <p className="muted small">{t('ideas_empty_sub')}</p>}
            {canSubmit && (
              <button type="button" className="btn btn-primary btn-sm" onClick={openCreateModal}>
                {t('ideas_submit_short')}
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="grid">
          {ideas.map((idea) => {
            const isAuthor = user && user.user_id === idea.author_id
            const isOpen = idea.status === 'open'

            return (
              <article key={idea.idea_id} className="card" style={{ display: 'flex', flexDirection: 'column' }}>
                <div className="card-top">
                  <span className="chip-tag">{t(`cat_${idea.category}`) || idea.category}</span>
                  <span className={`status ${idea.status === 'adopted' ? 'status-confirmed' : ''}`}>
                    {idea.status === 'adopted' ? t('ideas_status_adopted') : t('ideas_status_open')}
                  </span>
                </div>

                <h2 className="card-title">{idea.title}</h2>
                <p className="card-desc">{idea.description}</p>

                <ul className="meta-list small muted">
                  <li>{t('ideas_city')}: <strong>{idea.city}</strong></li>
                  <li>{t('ideas_suggested_spots')}: <strong>{idea.suggested_capacity}</strong></li>
                  <li>{t('ideas_author')}: <strong>{idea.author_name}</strong> ({idea.author_role})</li>
                </ul>

                {idea.created_project_id && (
                  <p className="small" style={{ marginTop: 0 }}>
                    <a
                      href={`#/projects/${idea.created_project_id}`}
                      className="organizer-link"
                      onClick={(e) => {
                        e.preventDefault()
                        navigate(`/projects/${idea.created_project_id}`)
                      }}
                    >
                      {t('ideas_view_project')} #{idea.created_project_id}
                    </a>
                  </p>
                )}

                <div className="card-bottom" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    disabled={!isOpen}
                    onClick={() => handleToggleVote(idea.idea_id)}
                  >
                    ▲ {t('ideas_vote')} ({idea.votes_count})
                  </button>

                  <div className="org-actions">
                    {isAuthor && isOpen && (
                      <>
                        <button type="button" className="btn btn-light btn-xs" onClick={() => openEditModal(idea)}>
                          {t('ideas_edit')}
                        </button>
                        <button type="button" className="btn btn-danger btn-xs" onClick={() => handleDeleteIdea(idea.idea_id)}>
                          {t('ideas_delete')}
                        </button>
                      </>
                    )}
                    {canAdopt && isOpen && (
                      <button type="button" className="btn btn-primary btn-xs" onClick={() => openAdoptModal(idea)}>
                        {t('ideas_adopt_btn')}
                      </button>
                    )}
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}

      {formOpen && (
        <div className="modal-backdrop" onClick={() => setFormOpen(false)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={handleSaveIdea}>
            <div className="modal-head">
              <h2 className="section-title">{editingIdea ? t('ideas_modal_edit') : t('ideas_modal_create')}</h2>
              <button type="button" className="btn btn-outline btn-xs" onClick={() => setFormOpen(false)}>✕</button>
            </div>

            <label className="field">
              <span className="field-label">{t('ideas_field_title')}</span>
              <input
                type="text"
                required
                minLength={3}
                maxLength={150}
                value={ideaForm.title}
                onChange={(e) => setIdeaForm({ ...ideaForm, title: e.target.value })}
                placeholder={t('ideas_placeholder_title')}
              />
            </label>

            <label className="field">
              <span className="field-label">{t('ideas_field_desc')}</span>
              <textarea
                required
                minLength={10}
                maxLength={2000}
                rows={4}
                value={ideaForm.description}
                onChange={(e) => setIdeaForm({ ...ideaForm, description: e.target.value })}
                placeholder={t('ideas_placeholder_desc')}
              />
            </label>

            <div className="two-col">
              <label className="field">
                <span className="field-label">{t('ideas_field_category')}</span>
                <select
                  value={ideaForm.category}
                  onChange={(e) => setIdeaForm({ ...ideaForm, category: e.target.value })}
                >
                  {CATEGORIES.filter((c) => c !== 'All').map((cat) => (
                    <option key={cat} value={cat}>{t(`cat_${cat}`)}</option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span className="field-label">{t('ideas_field_city')}</span>
                <input
                  type="text"
                  value={ideaForm.city}
                  onChange={(e) => setIdeaForm({ ...ideaForm, city: e.target.value })}
                />
              </label>
            </div>

            <label className="field">
              <span className="field-label">{t('ideas_field_spots')}</span>
              <input
                type="number"
                min={1}
                value={ideaForm.suggested_capacity}
                onChange={(e) => setIdeaForm({ ...ideaForm, suggested_capacity: e.target.value })}
              />
            </label>

            <div className="modal-actions">
              <button type="button" className="btn btn-outline" onClick={() => setFormOpen(false)}>{t('ideas_cancel')}</button>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? t('ideas_saving') : editingIdea ? t('ideas_save_changes') : t('ideas_publish')}
              </button>
            </div>
          </form>
        </div>
      )}

      {adoptingIdea && (
        <div className="modal-backdrop" onClick={() => setAdoptingIdea(null)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={handleAdoptIdea}>
            <div className="modal-head">
              <h2 className="section-title">{t('ideas_adopt_title')}: {adoptingIdea.title}</h2>
              <button type="button" className="btn btn-outline btn-xs" onClick={() => setAdoptingIdea(null)}>✕</button>
            </div>

            <label className="field">
              <span className="field-label">{t('ideas_field_address')}</span>
              <input
                type="text"
                value={adoptForm.address}
                onChange={(e) => setAdoptForm({ ...adoptForm, address: e.target.value })}
                placeholder={t('ideas_placeholder_address')}
              />
            </label>

            <div className="two-col">
              <label className="field">
                <span className="field-label">{t('ideas_field_city')}</span>
                <input
                  type="text"
                  value={adoptForm.city}
                  onChange={(e) => setAdoptForm({ ...adoptForm, city: e.target.value })}
                />
              </label>

              <label className="field">
                <span className="field-label">{t('ideas_field_max_cap')}</span>
                <input
                  type="number"
                  min={1}
                  required
                  value={adoptForm.max_capacity}
                  onChange={(e) => setAdoptForm({ ...adoptForm, max_capacity: e.target.value })}
                />
              </label>
            </div>

            <div className="two-col">
              <label className="field">
                <span className="field-label">{t('ideas_field_start')}</span>
                <input
                  type="datetime-local"
                  required
                  value={adoptForm.start_datetime}
                  onChange={(e) => setAdoptForm({ ...adoptForm, start_datetime: e.target.value })}
                />
              </label>

              <label className="field">
                <span className="field-label">{t('ideas_field_end')}</span>
                <input
                  type="datetime-local"
                  required
                  value={adoptForm.end_datetime}
                  onChange={(e) => setAdoptForm({ ...adoptForm, end_datetime: e.target.value })}
                />
              </label>
            </div>

            <div className="modal-actions">
              <button type="button" className="btn btn-outline" onClick={() => setAdoptingIdea(null)}>{t('ideas_cancel')}</button>
              <button type="submit" className="btn btn-primary" disabled={adopting}>
                {adopting ? t('ideas_creating') : t('ideas_create_project')}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  )
}