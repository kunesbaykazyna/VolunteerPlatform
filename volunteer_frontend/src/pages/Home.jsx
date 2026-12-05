import { useEffect, useState } from 'react'
import { useApp } from '../context'
import Icon from '../components/Icon'

// "How it works" steps (ported from the new-design landing page)
const STEPS = [
  { icon: 'search', title: 'step1_title', text: 'step1_text' },
  { icon: 'hand', title: 'step2_title', text: 'step2_text' },
  { icon: 'check', title: 'step3_title', text: 'step3_text' },
]

export default function Home() {
  const { t, api, user, navigate } = useApp()
  const [count, setCount] = useState(null)
  const [searchText, setSearchText] = useState('')

  useEffect(() => {
    api.get('/api/projects').then((r) => setCount(r.data.length)).catch(() => setCount(null))
  }, [api])

  return (
    <>
    <section className="hero">
      <div className="hero-inner">
        {count !== null && <span className="hero-badge">{t('hero_badge', count)}</span>}
        <h1 className="hero-title">
          {t('hero_t1')}<br />
          <em>{t('hero_t2')}</em> {t('hero_t3')}
        </h1>
        <p className="hero-sub">{t('hero_sub')}</p>
        <div className="hero-actions">
          <a href="#/projects" className="btn btn-light btn-lg">{t('hero_cta1')}</a>
          {!user && <a href="#/auth?tab=register" className="btn btn-ghost btn-lg">{t('hero_cta2')}</a>}
        </div>
        {/* global search: projects, ideas and organizations */}
        <form className="hero-search" onSubmit={(e) => { e.preventDefault(); navigate(`/search?q=${encodeURIComponent(searchText.trim())}`) }}>
          <label className="search">
            <Icon name="search" />
            <input type="search" value={searchText} onChange={(e) => setSearchText(e.target.value)} placeholder={t('search_global_ph')} />
          </label>
          <button className="btn btn-light">{t('home_search_btn')}</button>
        </form>
      </div>
    </section>
    <section className="steps">
      {STEPS.map((s, i) => (
        <div className="step" key={s.title}>
          <div className="step-icon"><Icon name={s.icon} size={20} /></div>
          <div>
            <h3>{i + 1}. {t(s.title)}</h3>
            <p>{t(s.text)}</p>
          </div>
        </div>
      ))}
    </section>
    </>
  )
}
