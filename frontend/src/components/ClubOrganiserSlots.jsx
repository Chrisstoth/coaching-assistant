import { useEffect, useState } from 'react'
import { api, whenAwake } from '../api'
import { defaultSelection, freePoolFor, pairsToSave } from '../clubOrganiserSlots'

// Pair each Club Organiser weekly slot with the matching pool slot in the
// timetable, so a register knows which Club Organiser session it belongs to.
// Uses the sign-in typed on this page once and keeps nothing but the pairs.
export default function ClubOrganiserSlots({ credentials }) {
  const [slots, setSlots] = useState(null)
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState({})
  const [manual, setManual] = useState({})
  const [reading, setReading] = useState(false)
  const [waking, setWaking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')

  const loadSlots = async () => {
    try {
      setSlots((await api.getClubOrganiserSlots()).slots)
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => { loadSlots() }, [])

  const ready = Boolean(credentials.username.trim() && credentials.password)

  const read = async () => {
    if (!ready || reading) return
    setReading(true)
    setError('')
    setSaved('')
    try {
      const body = {
        username: credentials.username.trim(), password: credentials.password,
        club_no: credentials.clubNo.trim(), section_no: credentials.sectionNo.trim(),
      }
      const result = await whenAwake(() => api.readClubOrganiserSlots(body), { onWaking: () => setWaking(true) })
      setData(result)
      setSlots(result.slots)
      setSelected(defaultSelection(result.suggestions))
      setManual({})
    } catch (e) {
      setError(e.message)
    }
    setWaking(false)
    setReading(false)
  }

  const pairs = data ? pairsToSave(data.suggestions, selected, manual, data.unmatched) : []

  const save = async () => {
    if (!pairs.length || saving) return
    setSaving(true)
    setError('')
    try {
      await api.saveClubOrganiserSlots(pairs)
      setSaved(`Paired ${pairs.length} session${pairs.length === 1 ? '' : 's'}.`)
      setData(null)
      await loadSlots()
    } catch (e) {
      setError(e.message)
    }
    setSaving(false)
  }

  const unlink = async (poolSlotId) => {
    setError('')
    try {
      await api.unlinkClubOrganiserSlot(poolSlotId)
      setSaved('')
      await loadSlots()
    } catch (e) {
      setError(e.message)
    }
  }

  const label = 'text-[11px] uppercase tracking-wide text-pool-500'

  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Pair your sessions</h2>
        <p className="text-xs text-pool-400 mt-1 pl-1 leading-relaxed">
          Club Organiser keeps its sessions as weekly slots (every Thursday 05:30 is one number). Pairing tells this app which of your timetable sessions is which.
        </p>
      </div>

      <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
        <p className="text-sm text-pool-200">
          {slots === null ? 'Reading what is paired…' : `${slots.length} session${slots.length === 1 ? '' : 's'} paired so far.`}
        </p>
        <button type="button" onClick={read} disabled={!ready || reading}
          className="w-full rounded-lg bg-pool-700 hover:bg-pool-600 disabled:opacity-50 text-pool-100 text-sm font-semibold px-4 py-2.5">
          {reading ? (waking ? 'Waking the server…' : 'Reading the sessions…') : 'Read the sessions from Club Organiser'}
        </button>
        {!ready && <p className="text-xs text-pool-500">Type your Club Organiser username and password at the top first. They are used for this once and not kept.</p>}
        {saved && <p className="text-xs text-green-400" role="status">{saved}</p>}
        {error && <p className="text-xs text-red-300">{error}</p>}
      </div>

      {data && (
        <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-4">
          {data.suggestions.length > 0 && (
            <div className="space-y-1.5">
              <p className={label}>Suggested: same day and start time</p>
              {data.suggestions.map(s => {
                const key = `${s.pool_slot_id}:${s.co_slot_id}`
                return (
                  <label key={key} className="flex items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-1" checked={Boolean(selected[key])}
                      onChange={e => setSelected(prev => ({ ...prev, [key]: e.target.checked }))} />
                    <span className="flex-1 min-w-0">
                      <span className="text-pool-100">{s.pool_label}</span>
                      <span className="block text-[11px] text-pool-500">Club Organiser: {s.co_label} (no. {s.co_slot_id})</span>
                    </span>
                  </label>
                )
              })}
            </div>
          )}

          {data.unmatched.length > 0 && (
            <div className="space-y-1.5">
              <p className={label}>On Club Organiser, no timetable session matched</p>
              {data.unmatched.map(u => (
                <div key={u.co_slot_id} className="flex items-center gap-2">
                  <span className="text-sm text-pool-200 flex-1 min-w-0">{u.co_label}</span>
                  <select aria-label={`Timetable session for ${u.co_label}`}
                    value={manual[u.co_slot_id] || ''}
                    onChange={e => setManual(prev => ({ ...prev, [u.co_slot_id]: e.target.value }))}
                    className="bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-xs text-pool-100 max-w-[50%]">
                    <option value="">Not one of ours</option>
                    {freePoolFor(data.free_pool_slots, manual, u.co_slot_id).map(p => (
                      <option key={p.pool_slot_id} value={p.pool_slot_id}>{p.pool_label}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          )}

          {data.suggestions.length === 0 && data.unmatched.length === 0 && (
            <p className="text-xs text-pool-500">Every session on Club Organiser is already paired.</p>
          )}

          {pairs.length > 0 && (
            <button type="button" onClick={save} disabled={saving}
              className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2.5">
              {saving ? 'Saving…' : `Pair ${pairs.length} session${pairs.length === 1 ? '' : 's'}`}
            </button>
          )}
        </div>
      )}

      {slots && slots.length > 0 && (
        <details className="bg-pool-800 border border-pool-700 rounded-xl">
          <summary className="px-4 py-3 text-sm font-semibold text-pool-100 cursor-pointer select-none">Paired sessions ({slots.length})</summary>
          <div className="px-4 pb-3 space-y-1.5">
            {slots.map(slot => (
              <div key={slot.pool_slot_id} className="flex items-center gap-2 text-sm">
                <span className="text-pool-100 flex-1 min-w-0">
                  {slot.pool_label} <span className="text-pool-500">↔ {slot.co_label || `no. ${slot.co_slot_id}`}</span>
                </span>
                {slot.on_site === false && <span className="text-[10px] text-amber-300">not on Club Organiser now</span>}
                <button type="button" onClick={() => unlink(slot.pool_slot_id)} className="text-xs text-pool-400">Unpair</button>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  )
}
