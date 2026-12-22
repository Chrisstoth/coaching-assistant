import { useEffect, useState } from 'react'
import { api } from '../api'

const when = iso => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : null)

/** The swimmer's own sign-in (the over-18s pilot, docs/design/swimmer-view.md), and
 * the goals they set themselves, read-only. Nothing here sends them anything. */
export default function SwimmerAccessCard({ swimmerId, firstName }) {
  const [state, setState] = useState(null)
  const [link, setLink] = useState('')
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')

  const load = () => api.getSwimmerAccess(swimmerId).then(setState).catch(err => setError(err.message))
  useEffect(() => { setLink(''); load() }, [swimmerId]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!state) return error ? <p className="text-sm text-red-400">{error}</p> : null

  const invite = async () => {
    if (state.access && !window.confirm(`Make a new link for ${firstName}? Their current one stops working.`)) return
    setError('')
    try {
      const { invite: code } = await api.inviteSwimmer(swimmerId)
      setLink(`${window.location.origin}/me/join#${code}`)
      setCopied(false)
      load()
    } catch (err) { setError(err.message) }
  }
  const revoke = async () => {
    if (!window.confirm(`Stop ${firstName}'s sign-in? They're signed out straight away.`)) return
    await api.revokeSwimmerAccess(swimmerId).catch(err => setError(err.message))
    setLink('')
    load()
  }
  const copy = () => navigator.clipboard?.writeText(link).then(() => setCopied(true))
  const preview = async () => {
    setError('')
    // Open the tab straight from the tap, or phones block it as a pop-up
    const tab = window.open('', '_blank')
    try {
      const { token } = await api.previewSwimmer(swimmerId)
      const url = `${window.location.origin}/me/preview#${token}`
      if (tab) tab.location.href = url
      else window.location.href = url
    } catch (err) {
      tab?.close()
      setError(err.message)
    }
  }

  const a = state.access
  return (
    <section className="desk-card p-4 pb-5 space-y-3">
      <div className="flex items-baseline justify-between">
        <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Swimmer access</p>
        <span className="text-[11px] text-pool-400">Pilot · over-18s · no AI</span>
      </div>

      {a ? (
        <p className="text-sm text-pool-200">
          {a.status === 'locked' ? 'Locked after too many wrong PINs. Make a new link to unlock.'
            : !a.pin_set ? `Link made ${when(a.created_at)}, not opened yet.`
              : `Signed in${a.last_seen ? `, last seen ${when(a.last_seen)}` : ''}${a.rules_accepted_at ? '' : ' · rules not accepted yet'}.`}
        </p>
      ) : (
        <p className="text-sm text-pool-400">
          {state.eligible ? `${firstName} can see their own sessions, load, times, season plan and goals. No messages either way.` : state.reason}
        </p>
      )}

      {link && (
        <div className="space-y-2">
          <p className="text-xs text-pool-300">Give this to {firstName} in person, at a session. Whoever opens it first chooses the PIN, so send it to no one else.</p>
          <div className="flex gap-2">
            <input readOnly value={link} onFocus={e => e.target.select()} className="flex-1 min-w-0 bg-pool-800 border border-pool-600 rounded-md px-2 py-2 text-xs text-pool-200" />
            <button type="button" onClick={copy} className="desk-btn desk-btn--sm px-3">{copied ? 'Copied' : 'Copy'}</button>
          </div>
          <p className="text-[11px] text-pool-400">You won&apos;t see this link again. Lost it? Make a new one.</p>
        </div>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}
      {state.pilot_on && state.eligible && (
        <div className="flex gap-2">
          <button type="button" onClick={invite} className="desk-btn desk-btn--primary flex-1">{a ? 'New link' : 'Make sign-in link'}</button>
          {a && <button type="button" onClick={revoke} className="desk-btn flex-1">Stop access</button>}
        </div>
      )}
      {!state.pilot_on && <p className="text-xs text-pool-400">The swimmer side is switched off on the server.</p>}
      <button type="button" onClick={preview} className="desk-btn w-full">See what {firstName} sees</button>

      <SharingPart swimmerId={swimmerId} firstName={firstName} state={state} onChange={load} onError={setError} />

      {state.own_goals.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-pool-700">
          <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">{firstName}&apos;s own goals · read only</p>
          {state.own_goals.map(g => (
            <details key={g.id} className="text-sm">
              <summary className="cursor-pointer text-pool-100">
                {g.label}{g.by_when ? <span className="text-pool-400"> · by {g.by_when}</span> : null}
                <span className="text-pool-400">
                  {g.status !== 'active' ? ` · ${g.status}` : ''}{g.updates[0] ? ` · last rated ${g.updates[0].rating}/5` : ''}
                </span>
              </summary>
              <ul className="mt-1 space-y-1 pl-3">
                {g.updates.map(u => (
                  <li key={u.id} className="text-pool-300">
                    <span className="font-semibold">{when(u.created_at)} · {u.rating}/5</span>{u.text ? ` · ${u.text}` : ''}
                  </li>
                ))}
                {!g.updates.length && <li className="text-pool-400">No updates yet.</li>}
              </ul>
            </details>
          ))}
          <p className="text-[11px] text-pool-400">You can read these but not change or answer them. Talk about them at a session.</p>
        </div>
      )}
    </section>
  )
}

const KIND_NAMES = { line: 'Set', session: 'Session', swim: 'Race', meet: 'Meet', week: 'Week', day: 'Day' }

/** Sharing agreements: the swimmer turns one on, the coach accepts. Then what they
 * shared, read-only. There's no reply: talk at a session. */
function SharingPart({ swimmerId, firstName, state, onChange, onError }) {
  const sharing = state.sharing || {}
  const shared = state.shared || { notes: [], trackers: [] }
  const anyAsked = Object.values(sharing).some(s => s.swimmer_at)
  if (!anyAsked && !shared.notes.length && !shared.trackers.length) return null

  const flip = async (kind, on) => {
    const ask = on
      ? `Accept ${firstName}'s ${kind}? You're agreeing to read what they share. You can't reply in the app: talk at a session.`
      : `Stop ${firstName}'s ${kind} sharing? Nothing new comes through, and they'd have to turn it on again.`
    if (!window.confirm(ask)) return
    try {
      await api.setSwimmerSharing(swimmerId, kind, on)
      onChange()
    } catch (err) { onError(err.message) }
  }

  return (
    <div className="space-y-2 pt-2 border-t border-pool-700">
      <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">Shared with you</p>
      {Object.entries(sharing).map(([kind, s]) => (s.swimmer_at || s.coach_at) && (
        <div key={kind} className="flex items-center justify-between gap-3 text-sm">
          <span className="text-pool-200">
            {firstName}&apos;s {kind}: {s.active ? `on since ${when(s.coach_at)}` : s.needs_parent && !s.parent_at ? 'waiting for a parent' : 'asked you to accept'}
          </span>
          {s.active
            ? <button type="button" onClick={() => flip(kind, false)} className="desk-btn desk-btn--sm px-3">Stop</button>
            : !s.coach_at && <button type="button" onClick={() => flip(kind, true)} className="desk-btn desk-btn--sm desk-btn--primary px-3">Accept</button>}
        </div>
      ))}
      {shared.notes.length > 0 && (
        <ul className="space-y-2">
          {shared.notes.map(n => (
            <li key={n.id} className="text-sm">
              <p className="text-xs text-pool-400">
                {when(n.created_at)} · <b className="text-pool-300">{KIND_NAMES[n.kind] || 'Note'}</b> · {n.label}{n.context ? ` · ${n.context}` : ''}
              </p>
              {n.text && <p className="text-pool-100 whitespace-pre-line">{n.text}</p>}
              {n.values.length > 0 && (
                <p className="text-xs text-pool-300">{n.values.map(v => `${v.tracker} ${v.value}`).join(' · ')}</p>
              )}
            </li>
          ))}
        </ul>
      )}
      {shared.trackers.length > 0 && (
        <div className="space-y-1">
          {shared.trackers.map(t => (
            <p key={t.id} className="text-sm text-pool-200">
              <b>{t.name}</b>: {t.values.slice(-6).map(v => v.value).join(' → ')}
            </p>
          ))}
        </div>
      )}
      <p className="text-[11px] text-pool-400">Read-only. You can&apos;t reply here: talk about it at a session.</p>
    </div>
  )
}
