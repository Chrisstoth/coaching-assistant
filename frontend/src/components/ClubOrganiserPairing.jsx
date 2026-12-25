import { useEffect, useState } from 'react'
import { api, whenAwake } from '../api'
import { defaultSelection, freeFor, pairsToSave } from '../clubOrganiserLinks'

// Pair each Club Organiser swimmer with the swimmer here, so the register can
// later be sent across. The squad is read off a Club Organiser sheet using the
// sign-in typed above (used once, not kept); only the confirmed pairs are saved:
// Club Organiser's number for the swimmer and the name it carried.
export default function ClubOrganiserPairing({ credentials }) {
  const [links, setLinks] = useState(null)
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState({})
  const [manual, setManual] = useState({})
  const [reading, setReading] = useState(false)
  const [waking, setWaking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')

  const loadLinks = async () => {
    try {
      setLinks((await api.getClubOrganiserLinks()).links)
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => { loadLinks() }, [])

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
      const result = await whenAwake(() => api.readClubOrganiserRoster(body), { onWaking: () => setWaking(true) })
      setData(result)
      setLinks(result.links)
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
      await api.saveClubOrganiserLinks(pairs)
      setSaved(`Paired ${pairs.length} swimmer${pairs.length === 1 ? '' : 's'}.`)
      setData(null)
      await loadLinks()
    } catch (e) {
      setError(e.message)
    }
    setSaving(false)
  }

  const unlink = async (swimmerId) => {
    setError('')
    try {
      await api.unlinkClubOrganiser(swimmerId)
      setSaved('')
      await loadLinks()
    } catch (e) {
      setError(e.message)
    }
  }

  const label = 'text-[11px] uppercase tracking-wide text-pool-500'

  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Pair your swimmers</h2>
        <p className="text-xs text-pool-400 mt-1 pl-1 leading-relaxed">
          Club Organiser knows each swimmer by a number. Pairing tells this app which number is which swimmer. Nothing is paired until you confirm it.
        </p>
      </div>

      <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
        <p className="text-sm text-pool-200">
          {links === null ? 'Reading what is paired…' : `${links.length} swimmer${links.length === 1 ? '' : 's'} paired so far.`}
        </p>
        <button type="button" onClick={read} disabled={!ready || reading}
          className="w-full rounded-lg bg-pool-700 hover:bg-pool-600 disabled:opacity-50 text-pool-100 text-sm font-semibold px-4 py-2.5">
          {reading ? (waking ? 'Waking the server…' : 'Reading the squad…') : 'Read the squad from Club Organiser'}
        </button>
        {!ready && <p className="text-xs text-pool-500">Type your Club Organiser username and password above first. They are used for this once and not kept.</p>}
        {saved && <p className="text-xs text-green-400" role="status">{saved}</p>}
        {error && <p className="text-xs text-red-300">{error}</p>}
      </div>

      {data && (
        <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-4">
          {data.suggestions.length > 0 && (
            <div className="space-y-1.5">
              <p className={label}>Suggested: tick the ones that are right</p>
              {data.suggestions.map(s => {
                const key = `${s.swimmer_id}:${s.co_user_id}`
                return (
                  <label key={key} className="flex items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-1" checked={Boolean(selected[key])}
                      onChange={e => setSelected(prev => ({ ...prev, [key]: e.target.checked }))} />
                    <span className="flex-1 min-w-0">
                      <span className="text-pool-100">{s.swimmer_name}</span>
                      <span className="block text-[11px] text-pool-500">
                        Club Organiser has them as “{s.co_name}” · {s.confidence}
                        {s.confidence === 'close name' ? ' (check this one)' : ''}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>
          )}

          {data.unmatched.length > 0 && (
            <div className="space-y-1.5">
              <p className={label}>On Club Organiser, no name matched</p>
              {data.unmatched.map(u => (
                <div key={u.co_user_id} className="flex items-center gap-2">
                  <span className="text-sm text-pool-200 flex-1 min-w-0 truncate">{u.co_name}</span>
                  <select aria-label={`Swimmer for ${u.co_name}`}
                    value={manual[u.co_user_id] || ''}
                    onChange={e => setManual(prev => ({ ...prev, [u.co_user_id]: e.target.value }))}
                    className="bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-xs text-pool-100 max-w-[50%]">
                    <option value="">Not in this app</option>
                    {freeFor(data.free_swimmers, manual, u.co_user_id).map(s => (
                      <option key={s.id} value={s.id}>{s.name}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          )}

          {data.suggestions.length === 0 && data.unmatched.length === 0 && (
            <p className="text-xs text-pool-500">Everyone on the sheet is already paired.</p>
          )}

          {data.links.some(l => l.on_sheet === false) && (
            <p className="text-xs text-amber-300">
              Some paired swimmers were not on this sheet. That is fine if they train in another group.
            </p>
          )}

          {pairs.length > 0 && (
            <button type="button" onClick={save} disabled={saving}
              className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2.5">
              {saving ? 'Saving…' : `Pair ${pairs.length} swimmer${pairs.length === 1 ? '' : 's'}`}
            </button>
          )}
        </div>
      )}

      {links && links.length > 0 && (
        <details className="bg-pool-800 border border-pool-700 rounded-xl">
          <summary className="px-4 py-3 text-sm font-semibold text-pool-100 cursor-pointer select-none">Paired swimmers ({links.length})</summary>
          <div className="px-4 pb-3 space-y-1.5">
            {links.map(link => (
              <div key={link.swimmer_id} className="flex items-center gap-2 text-sm">
                <span className="text-pool-100 flex-1 min-w-0 truncate">
                  {link.swimmer_name} <span className="text-pool-500">↔ {link.co_name || `no. ${link.co_user_id}`}</span>
                </span>
                {link.on_sheet === false && <span className="text-[10px] text-amber-300">not on this sheet</span>}
                <button type="button" onClick={() => unlink(link.swimmer_id)} className="text-xs text-pool-400">Unpair</button>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  )
}
