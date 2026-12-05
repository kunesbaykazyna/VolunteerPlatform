import { useCallback, useEffect, useState } from 'react'
import { useApp } from '../context'
import { errorText } from '../api'
import Icon from '../components/Icon'
import { categoryLabel } from '../categoryLabel'

const LOCAL = {
  en: {
    st_attended: 'Attended', cert_download: 'Download certificate (PDF)',
    progress_title: 'Your volunteer progress', total_hours: 'Total hours', certificates: 'Certificates', level: 'Level',
    to_next: '{h} more hours to level “{level}”', max_level: 'You have reached the highest level. Thank you!',
    letter_btn: 'Recommendation letter (PDF)', letter_locked: 'Recommendation letter unlocks at {h} hours',
    lvl_seedling: 'Seedling', lvl_sprout: 'Sprout', lvl_tree: 'Tree', lvl_grove: 'Grove', lvl_forest: 'Forest',
  },
  ru: {
    st_attended: 'Участвовал', cert_download: 'Скачать сертификат (PDF)',
    progress_title: 'Ваш волонтёрский прогресс', total_hours: 'Всего часов', certificates: 'Сертификатов', level: 'Уровень',
    to_next: 'Ещё {h} ч до уровня «{level}»', max_level: 'Вы достигли высшего уровня. Спасибо!',
    letter_btn: 'Рекомендательное письмо (PDF)', letter_locked: 'Рекомендательное письмо откроется при {h} часах',
    lvl_seedling: 'Росток', lvl_sprout: 'Побег', lvl_tree: 'Дерево', lvl_grove: 'Роща', lvl_forest: 'Лес',
  },
  kz: {
    st_attended: 'Қатысты', cert_download: 'Сертификатты жүктеу (PDF)',
    progress_title: 'Сіздің еріктілік прогресіңіз', total_hours: 'Барлық сағат', certificates: 'Сертификаттар', level: 'Деңгей',
    to_next: '«{level}» деңгейіне дейін тағы {h} сағат', max_level: 'Сіз ең жоғары деңгейге жеттіңіз. Рахмет!',
    letter_btn: 'Ұсыныс хат (PDF)', letter_locked: 'Ұсыныс хат {h} сағатта ашылады',
    lvl_seedling: 'Көшет', lvl_sprout: 'Өскін', lvl_tree: 'Ағаш', lvl_grove: 'Тоғай', lvl_forest: 'Орман',
  },
}

export default function MyApplications() {
  const { t, lang, api, user, fmtDate, fmtTime, showToast } = useApp()
  const [items, setItems] = useState([])
  const [progress, setProgress] = useState(null)
  const [state, setState] = useState('loading')

  const lt = (k) => (LOCAL[lang] || LOCAL.en)[k]
  const levelName = (key) => lt(`lvl_${key}`)

  const load = useCallback(() => {
    api.get(`/api/users/${user.user_id}/applications`)
      .then((r) => { setItems(r.data); setState('ready') })
      .catch(() => setState('error'))
    api.get(`/api/users/${user.user_id}/progress`)
      .then((r) => setProgress(r.data))
      .catch(() => {})
  }, [api, user.user_id])

  useEffect(() => { load() }, [load])

  const withdraw = async (id) => {
    try {
      await api.delete(`/api/applications/${id}`)
      showToast(t('apps_withdrawn'))
      load()
    } catch (e) {
      showToast(errorText(e, t('load_error')), 'error')
    }
  }

  const downloadPdf = async (url, filename) => {
    try {
      const res = await api.get(url, { responseType: 'blob' })
      const blobUrl = window.URL.createObjectURL(res.data)
      const link = document.createElement('a')
      link.href = blobUrl
      link.download = filename
      link.click()
      window.URL.revokeObjectURL(blobUrl)
    } catch (e) {
      showToast(errorText(e, t('load_error')), 'error')
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('apps_title')}</h1>
          <p className="page-sub">{t('apps_sub')}</p>
        </div>
      </div>

      {progress && (
        <section className="card" style={{ marginBottom: 24 }}>
          <h2 className="section-title">{lt('progress_title')}</h2>
          <div className="stats" style={{ marginBottom: 16 }}>
            <div className="stat"><strong>{progress.total_hours}</strong><span>{lt('total_hours')}</span></div>
            <div className="stat"><strong>{progress.certificates_count}</strong><span>{lt('certificates')}</span></div>
            <div className="stat stat-accent"><strong>{progress.level}</strong><span>{lt('level')}: {levelName(progress.level_key)}</span></div>
          </div>
          {progress.next_level_key ? (
            <>
              <div style={{ height: 10, borderRadius: 999, background: 'rgba(128,128,128,0.25)', overflow: 'hidden' }}>
                <div style={{ width: `${progress.progress_percent}%`, height: '100%', background: 'var(--primary, #2e6b4e)' }} />
              </div>
              <p className="muted small" style={{ marginTop: 8 }}>
                {lt('to_next').replace('{h}', progress.hours_to_next).replace('{level}', levelName(progress.next_level_key))}
              </p>
            </>
          ) : (
            <p className="muted small">{lt('max_level')}</p>
          )}
          {progress.letter_available ? (
            <button className="btn btn-primary btn-sm" style={{ marginTop: 12 }}
              onClick={() => downloadPdf(`/api/users/${user.user_id}/recommendation-letter`, 'recommendation-letter.pdf')}>
              {lt('letter_btn')}
            </button>
          ) : (
            <p className="muted small" style={{ marginTop: 12 }}>
              {lt('letter_locked').replace('{h}', progress.letter_min_hours)}
            </p>
          )}
        </section>
      )}

      {state === 'loading' && <p className="muted">{t('loading')}</p>}
      {state === 'error' && <p className="notice error">{t('load_error')}</p>}
      {state === 'ready' && items.length === 0 && (
        <div className="empty-box">
          <p className="muted">{t('apps_none')}</p>
          <a href="#/projects" className="btn btn-primary">{t('apps_find')}</a>
        </div>
      )}

      <div className="grid grid-2">
        {items.map((a) => (
          <article key={a.registration_id} className="card">
            <div className="card-top">
              <span className="chip-tag">{categoryLabel(t, a.category)}</span>
              <div className="card-badges">
                {a.project_status === 'cancelled' && <span className="status status-cancelled">{t('cancelled_badge')}</span>}
                <span className={`status status-${a.status === 'attended' ? 'confirmed' : a.status}`}>
                  {a.status === 'attended' ? lt('st_attended') : t(`st_${a.status}`)}
                </span>
              </div>
            </div>
            <h3 className="card-title"><a href={`#/projects/${a.project_id}`}>{a.title}</a></h3>
            <p className="muted small">{a.organizer_name}</p>
            {a.motivation && <div className="submitted-motivation"><strong>{t('your_motivation')}</strong><p>{a.motivation}</p></div>}
            {a.status === 'cancelled' && a.rejection_reason && <p className="rejection-copy">{t('rejected_reason', a.rejection_reason)}</p>}
            {a.project_status === 'cancelled' && a.cancellation_reason && <p className="rejection-copy">{t('cancellation_reason_text', a.cancellation_reason)}</p>}
            <ul className="meta-list">
              <li><Icon name="calendar" /> {fmtDate(a.start_datetime)} · {fmtTime(a.start_datetime)}</li>
              {a.city && <li><Icon name="pin" /> {a.city}</li>}
            </ul>
            <div className="card-bottom">
              {a.certificate_id && (
                <button className="btn btn-primary btn-sm"
                  onClick={() => downloadPdf(`/api/certificates/${a.certificate_id}/pdf`, `certificate-${a.certificate_id}.pdf`)}>
                  {lt('cert_download')}
                </button>
              )}
              {a.status !== 'attended' && (
                <button className="btn btn-outline btn-sm" onClick={() => withdraw(a.registration_id)}>{t('apps_withdraw')}</button>
              )}
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}