import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { NewLink } from './SquadSignIns'
import Terms, { AgreeToTerms } from './Terms'

const when = iso => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : null)

/** The coach's own terms, agreed once before letting any land coach in. */
export function CoachTerms({ onAgreed }) {
  const [terms, setTerms] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { api.getCoachTerms().then(setTerms).catch(err => setError(err.message)) }, [])
  if (!terms) return <p className="text-sm text-pool-400">{error || 'Loading…'}</p>
  return (
    <div className="space-y-3">
      <p className="text-sm text-pool-200">{terms.accepted_at ? `You agreed to these on ${when(terms.accepted_at)}.` : 'Read and agree to these first. They cover you, the swimmers and any land coach.'}</p>
      <Terms sections={terms.sections} />
      {!terms.accepted_at && <AgreeToTerms onAgree={() => api.acceptCoachTerms(terms.version).then(onAgreed)} />}
    </div>
  )
}

function statusWords(c) {
  if (c.status === 'locked') return 'Locked after wrong PINs'
  if (!c.signed_in) return 'Link not opened yet'
  return [`Signed in${c.last_seen ? `, last seen ${when(c.last_seen)}` : ''}`, !c.terms_at && 'terms not accepted yet'].filter(Boolean).join(' · ')
}

/** Everyone who sets land training: the club's own, added here, and the ones swimmers brought. */
export default function LandCoaches() {
  const [people, setPeople] = useState(null)
  const [name, setName] = useState('')
  const [made, setMade] = useState(null)
  const [terms, setTerms] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { api.getLandCoaches().then(r => setPeople(r.land_coaches)).catch(err => setError(err.message)) }, [])

  const run = async call => {
    setError('')
    try {
      const r = await call()
      setPeople(r.land_coaches)
      setMade(r.invite ? r : null)
      return true
    } catch (err) {
      if (err.message === 'terms') setTerms(true)
      else setError(err.message)
      return false
    }
  }
  const add = () => run(() => api.addLandCoach(name)).then(ok => ok && setName(''))
  const relink = c => window.confirm(`Make a new link for ${c.name}? Their current sign-in stops working.`) && run(() => api.newLandCoachLink(c.id))
  const stop = c => window.confirm(`Stop ${c.name}? They're signed out now and lose every swimmer.`) && run(() => api.revokeLandCoach(c.id))

  return (
    <section className="desk-card p-4 pb-5 space-y-3">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Land coaches</p>
        <button type="button" onClick={() => setTerms(!terms)} className="text-[11px] text-pool-400 underline">{terms ? 'Hide the terms' : 'Your terms of use'}</button>
      </div>
      <p className="text-sm text-pool-300">
        Add the club&apos;s own here and swimmers can pick them, or a swimmer brings their own. Nobody sees a swimmer until that swimmer asks and you accept on the swimmer&apos;s page.
      </p>
      {terms && <CoachTerms onAgreed={() => setTerms(false)} />}
      {(people || []).map(c => (
        <div key={c.id} className="space-y-1 border-t border-pool-700 pt-3">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm font-medium text-pool-100">{c.name} <span className="font-normal text-pool-400">· {c.kind === 'club' ? 'club' : "a swimmer's own"}</span></p>
              <p className="text-xs text-pool-300">{statusWords(c)}</p>
              <p className="text-xs text-pool-400">
                {c.swimmers.length ? c.swimmers.map((s, i) => (
                  <span key={s.id}>{i ? ', ' : ''}<Link to={`/swimmers/${s.id}`} className="underline">{s.name}</Link>{s.active ? '' : ' (waiting)'}</span>
                )) : 'No swimmers yet'}
              </p>
            </div>
            <div className="flex shrink-0 gap-2">
              <button type="button" onClick={() => relink(c)} className="desk-btn desk-btn--sm px-3">New link</button>
              <button type="button" onClick={() => stop(c)} className="desk-btn desk-btn--sm px-3">Stop</button>
            </div>
          </div>
        </div>
      ))}
      {made && (
        <div className="space-y-2 border-t border-pool-700 pt-3">
          <p className="text-xs text-pool-300">Give this to {made.name} alone: whoever opens it first chooses the PIN. You won&apos;t see it again.</p>
          <ul><NewLink key={made.invite} row={made} url={`${window.location.origin}/land-coach/join#${made.invite}`} /></ul>
        </div>
      )}
      <div className="flex gap-2 border-t border-pool-700 pt-3">
        <input value={name} onChange={e => setName(e.target.value)} maxLength={60} placeholder="Club land coach's name" aria-label="Club land coach's name"
          className="flex-1 min-w-0 bg-pool-800 border border-pool-600 rounded-md px-3 py-2 text-sm text-pool-100" />
        <button type="button" disabled={!name.trim()} onClick={add} className="desk-btn desk-btn--sm px-4">Add</button>
      </div>
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
    </section>
  )
}
