import { useState } from 'react'
import { api } from '../api'
import { askWords } from '../clubHubLinks'
import { useLevelWords } from './SessionPresentationProvider'

// For a swimmer linked to the club hub: they are not removed or moved here. The coach asks,
// and a senior leader approves (or declines) it in the hub, which then changes the club list.
export default function ClubHubAsk({ swimmer, onChanged }) {
  const lw = useLevelWords()
  const pending = swimmer.club_hub?.pending_request
  const [kind, setKind] = useState(null)
  const [squads, setSquads] = useState(null)
  const [squad, setSquad] = useState('')
  const [effective, setEffective] = useState(new Date().toLocaleDateString('en-CA'))
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const start = async (next) => {
    setKind(next)
    setError('')
    if (next === 'move' && !squads) {
      try { setSquads((await api.getClubHubSquads()).squads.filter(s => s !== swimmer.squad)) } catch (e) { setError(e.message) }
    }
  }

  const send = async () => {
    if (busy || (kind === 'move' && !squad)) return
    setBusy(true)
    setError('')
    try {
      await api.askClubHub({ swimmer_id: swimmer.id, kind, squad: kind === 'move' ? squad : null, effective, note: note.trim() || null })
      setKind(null)
      onChanged?.()
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  const withdraw = async () => {
    setBusy(true)
    setError('')
    try { await api.withdrawClubHubAsk(pending.id); onChanged?.() } catch (e) { setError(e.message) }
    setBusy(false)
  }

  const box = 'w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none'
  return (
    <div className="space-y-2 pt-3 border-t border-pool-700">
      <p className="text-xs text-pool-400">
        {swimmer.name} is in the club hub's list, so leaving the club or moving {lw.squad} is asked for there: a senior leader approves it.
      </p>
      {pending ? (
        <div className="rounded-lg bg-pool-900/40 border border-pool-700 p-3 space-y-1">
          <p className="text-sm text-pool-100">Asked: {askWords(pending)}</p>
          <p className="text-xs text-amber-300">Waiting for leadership in the club hub.</p>
          <button type="button" onClick={withdraw} disabled={busy} className="text-xs text-pool-400 underline">Withdraw the ask</button>
        </div>
      ) : !kind ? (
        <div className="flex gap-2">
          <button type="button" onClick={() => start('leave')} className="flex-1 bg-pool-700 rounded-lg py-2.5 text-sm font-semibold text-pool-100">Left the club…</button>
          <button type="button" onClick={() => start('move')} className="flex-1 bg-pool-700 rounded-lg py-2.5 text-sm font-semibold text-pool-100">Move {lw.squad}…</button>
        </div>
      ) : (
        <div className="space-y-2">
          {kind === 'move' && (
            <select value={squad} onChange={e => setSquad(e.target.value)} aria-label="Squad to move to" className={box}>
              <option value="">{squads ? `Move to which ${lw.squad}?` : `Reading the club’s ${lw.squads}…`}</option>
              {(squads || []).map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
          <label className="block">
            <span className="text-xs text-pool-400">{kind === 'leave' ? 'Leaving date' : 'From'}</span>
            <input type="date" value={effective} onChange={e => setEffective(e.target.value)} className={box} />
          </label>
          <textarea value={note} onChange={e => setNote(e.target.value)} rows={2} maxLength={500} className={box}
            placeholder={kind === 'leave' ? 'Anything leadership should know (optional)' : 'Why (optional), e.g. ready to move up'} />
          <div className="flex gap-2">
            <button type="button" onClick={() => setKind(null)} className="flex-1 bg-pool-700 rounded-lg py-2.5 text-sm font-semibold">Cancel</button>
            <button type="button" onClick={send} disabled={busy || (kind === 'move' && !squad)}
              className="flex-1 bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2.5 text-sm font-semibold">
              {busy ? 'Sending…' : 'Ask leadership'}
            </button>
          </div>
        </div>
      )}
      {error && <p className="text-xs text-red-300">{error}</p>}
    </div>
  )
}
