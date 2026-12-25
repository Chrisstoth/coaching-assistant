import { useEffect, useState } from 'react'
import { api } from '../api'
import { setsWords } from '../landTraining'
import { dayLabel } from '../swimmerView'
import { CoachTerms } from './LandCoaches'

const STATUS = { open: 'to do', done: 'done', skipped: 'skipped' }

/** The land coaches one swimmer asked for, and everything they've set. The coach accepts,
 * chooses what they see of an injury, pauses a session or stops them. Hidden until there's one. */
export default function SwimmerLandCoaches({ swimmerId, firstName }) {
  const [data, setData] = useState(null)
  const [accepting, setAccepting] = useState(null)      // the link waiting on the coach's own terms
  const [error, setError] = useState('')
  const [all, setAll] = useState(false)
  useEffect(() => {
    let live = true
    setData(null)
    setAccepting(null)
    api.getSwimmerLandCoaches(swimmerId).then(r => live && setData(r)).catch(err => live && setError(err.message))
    return () => { live = false }
  }, [swimmerId])
  if (error && !data) return <p className="mb-4 text-sm text-red-400">Land coach: {error}</p>
  if (!data || (!data.links.length && !data.sets.length)) return null

  const run = async call => {
    setError('')
    try { setData(await call()); return true } catch (err) { setError(err.message); return false }
  }
  const accept = l => {
    if (!window.confirm(`Let ${l.name} see ${firstName}'s training? They'll see sessions, attendance, load, the season plan, galas, goals and shared land training. Check first that you know who they are, and that the club is happy with their qualifications and checks.`)) return
    if (data.terms_accepted) run(() => api.acceptLandCoach(l.id))
    else setAccepting(l)
  }
  const stop = l => window.confirm(`Stop ${l.name} for ${firstName}? They lose access now, and sessions not done yet go.`) && run(() => api.stopLandCoach(l.id))
  const flipNote = (l, id) => run(() => api.showLandCoachNotes(l.id, l.shown_note_ids.includes(id) ? l.shown_note_ids.filter(x => x !== id) : [...l.shown_note_ids, id]))
  const kinds = Object.fromEntries(data.options.kinds)
  const sets = all ? data.sets : data.sets.slice(0, 4)

  return (
    <section className="desk-card mb-4 p-4 pb-5 space-y-3">
      <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Land coach</p>
      {data.links.map(l => (
        <div key={l.id} className="space-y-1.5">
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-pool-200">
              <b className="text-pool-100">{l.name}</b> · {l.kind === 'club' ? 'club' : `${firstName}'s own`}: {l.active
                ? (l.signed_in ? 'on' : 'on, link not opened yet') : l.needs_parent && !l.parent_at ? 'waiting for a parent' : `${firstName} asked, waiting for you`}
            </p>
            <span className="flex shrink-0 gap-2">
              {!l.coach_at && <button type="button" onClick={() => accept(l)} className="desk-btn desk-btn--sm desk-btn--primary px-3">Accept</button>}
              <button type="button" onClick={() => stop(l)} className="desk-btn desk-btn--sm px-3">{l.coach_at ? 'Stop' : 'Say no'}</button>
            </span>
          </div>
          {l.active && data.notes.map(n => (
            <label key={n.id} className="flex items-start gap-2 text-xs text-pool-300">
              <input type="checkbox" checked={l.shown_note_ids.includes(n.id)} onChange={() => flipNote(l, n.id)} className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Show them: {n.title}{n.impact ? ` (${n.impact})` : ''}</span>
            </label>
          ))}
        </div>
      ))}
      {accepting && (
        <div className="space-y-2 border-t border-pool-700 pt-3">
          <CoachTerms onAgreed={() => run(() => api.acceptLandCoach(accepting.id)).then(() => setAccepting(null))} />
        </div>
      )}
      {sets.length > 0 && (
        <div className="divide-y divide-pool-700 border-t border-pool-700">
          {sets.map(s => (
            <div key={s.id} className="space-y-1 py-2">
              <div className="flex items-start justify-between gap-3">
                <p className="min-w-0 text-sm">
                  <b className="text-pool-100">{s.title}</b>
                  <span className="block text-xs text-pool-400">
                    {[s.date ? dayLabel(s.date) : 'Any day', s.title !== kinds[s.kind] && kinds[s.kind], s.minutes && `${s.minutes} min`, `from ${s.by}`, s.paused ? 'paused by you' : STATUS[s.status]].filter(Boolean).join(' · ')}
                  </span>
                </p>
                {s.status === 'open' && (
                  <button type="button" onClick={() => run(() => api.pauseLandSet(s.id, !s.paused))} className="desk-btn desk-btn--sm shrink-0 px-3">{s.paused ? 'Put back' : 'Pause'}</button>
                )}
              </div>
              {s.exercises.map((e, i) => <p key={i} className="text-xs text-pool-300"><b className="text-pool-200">{e.name}</b> {setsWords(e)}</p>)}
              {s.note && <p className="text-xs text-pool-200">{s.note}</p>}
            </div>
          ))}
        </div>
      )}
      {!all && data.sets.length > 4 && <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show all {data.sets.length}</button>}
      {data.suggested > 0 && <p className="text-xs text-pool-400">{data.suggested} land goal{data.suggested === 1 ? '' : 's'} suggested, waiting for {firstName}.</p>}
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
      <p className="text-[11px] text-pool-400">You see everything they set. Pausing takes a session off {firstName}&apos;s list. {firstName} can stop a land coach any time too.</p>
    </section>
  )
}
