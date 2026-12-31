import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, whenAwake } from '../api'
import { changeWords, confidenceWords, defaultSelection, hubChoices, pairsToSave } from '../clubHubLinks'

// The club hub owns the club's list of swimmers. Pairing tells this app which hub
// swimmer is which swimmer here, once; only the confirmed pairs are kept (the hub's
// ID, a Tiref or a temporary T0001, and the name it carried).
export default function ClubHub() {
  const [status, setStatus] = useState(null)
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState({})
  const [manual, setManual] = useState({})
  const [reading, setReading] = useState(false)
  const [waking, setWaking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [refreshing, setRefreshing] = useState(false)

  const loadStatus = async () => {
    try {
      setStatus(await api.getClubHubStatus())
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => { loadStatus() }, [])

  const links = data?.links || status?.links || null

  const read = async () => {
    if (reading) return
    setReading(true)
    setError('')
    setSaved('')
    try {
      const result = await whenAwake(() => api.readClubHub(), { onWaking: () => setWaking(true) })
      setData(result)
      setSelected(defaultSelection(result.suggestions))
      setManual({})
      if (result.brought_in?.length) await loadStatus()
    } catch (e) {
      setError(e.message)
    }
    setWaking(false)
    setReading(false)
  }

  const pairs = data ? pairsToSave(data.suggestions, selected, manual, data.free_hub) : []

  const save = async () => {
    if (!pairs.length || saving) return
    setSaving(true)
    setError('')
    try {
      const result = await api.saveClubHubLinks(pairs)
      const brought = result.brought_in
      setSaved(`Paired ${pairs.length} swimmer${pairs.length === 1 ? '' : 's'}.` + (brought === null
        ? ' Their details come in from the hub the next time it is read.'
        : ` ${brought.length} detail${brought.length === 1 ? '' : 's'} brought in from the hub.`))
      setData(null)
      await loadStatus()
    } catch (e) {
      setError(e.message)
    }
    setSaving(false)
  }

  const unlink = async (swimmerId) => {
    setError('')
    try {
      await api.unlinkClubHub(swimmerId)
      setSaved('')
      setData(null)
      await loadStatus()
    } catch (e) {
      setError(e.message)
    }
  }

  const refresh = async () => {
    if (refreshing) return
    setRefreshing(true)
    setError('')
    setSaved('')
    try {
      const result = await whenAwake(() => api.refreshClubHub(), { onWaking: () => setWaking(true) })
      setSaved(result.changed.length
        ? `${result.changed.length} detail${result.changed.length === 1 ? '' : 's'} brought in from the hub.`
        : 'Everyone already matches the hub.')
      await loadStatus()
    } catch (e) {
      setError(e.message)
    }
    setWaking(false)
    setRefreshing(false)
  }

  const label = 'text-[11px] uppercase tracking-wide text-pool-500'
  const hubName = status?.hub_url ? status.hub_url.replace(/^https?:\/\//, '') : 'the club hub'

  return (
    <div className="p-4 space-y-5 pb-8">
      <header className="pt-2">
        <Link to="/settings" className="text-xs text-pool-400">‹ Settings</Link>
        <h1 className="text-xl font-bold tracking-tight mt-1">Club hub</h1>
        <p className="text-pool-400 text-sm mt-0.5 leading-relaxed">
          The club hub ({hubName}) keeps the club's list of swimmers: name, date of birth, F/M, squad and Tiref.
          Pair your swimmers with it once, so both apps show the same swimmer.
        </p>
      </header>

      <section className="space-y-3">
        <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
          {status && !status.configured && (
            <p className="text-sm text-amber-300">
              Not connected yet. The server needs the club hub's app key (BPSC_APP_KEY) before it can read the hub.
            </p>
          )}
          <p className="text-sm text-pool-200">
            {links === null ? 'Reading what is paired…' : `${links.length} swimmer${links.length === 1 ? '' : 's'} paired so far.`}
          </p>
          <button type="button" onClick={read} disabled={reading || (status && !status.configured)}
            className="w-full rounded-lg bg-pool-700 hover:bg-pool-600 disabled:opacity-50 text-pool-100 text-sm font-semibold px-4 py-2.5">
            {reading ? (waking ? 'Waking the server…' : 'Reading the club list…') : 'Read the club list from the hub'}
          </button>
          <p className="text-xs text-pool-500">Reading suggests who is who. Nothing is paired until you confirm it.</p>
          {saved && <p className="text-xs text-green-400" role="status">{saved}</p>}
          {error && <p className="text-xs text-red-300">{error}</p>}
        </div>

        {data && (
          <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-4">
            {data.suggestions.length > 0 && (
              <div className="space-y-1.5">
                <p className={label}>Suggested: tick the ones that are right</p>
                {data.suggestions.map(s => {
                  const key = `${s.swimmer_id}:${s.hub_id}`
                  return (
                    <label key={key} className="flex items-start gap-2 text-sm">
                      <input type="checkbox" className="mt-1" checked={Boolean(selected[key])}
                        onChange={e => setSelected(prev => ({ ...prev, [key]: e.target.checked }))} />
                      <span className="flex-1 min-w-0">
                        <span className="text-pool-100">{s.swimmer_name}</span>
                        <span className="block text-[11px] text-pool-500">
                          The hub has “{s.hub_name}”{s.hub_squad ? `, ${s.hub_squad}` : ''}
                          {s.hub_status !== 'active' ? ` (${s.hub_status})` : ''} · {confidenceWords(s.confidence)}
                        </span>
                      </span>
                    </label>
                  )
                })}
              </div>
            )}

            {data.unmatched.length > 0 && (
              <div className="space-y-1.5">
                <p className={label}>Here, nothing in the hub matched</p>
                {data.unmatched.map(u => (
                  <div key={u.swimmer_id} className="flex items-center gap-2">
                    <span className="text-sm text-pool-200 flex-1 min-w-0 truncate">{u.swimmer_name}</span>
                    <select aria-label={`Club hub swimmer for ${u.swimmer_name}`}
                      value={manual[u.swimmer_id] || ''}
                      onChange={e => setManual(prev => ({ ...prev, [u.swimmer_id]: e.target.value }))}
                      className="bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-xs text-pool-100 max-w-[55%]">
                      <option value="">Not paired yet</option>
                      {hubChoices(data.free_hub, manual, u.swimmer_id).map(group => (
                        <optgroup key={group.squad} label={group.squad}>
                          {group.swimmers.map(h => (
                            <option key={h.id} value={h.id}>{h.name}{h.dob ? ` (${h.dob.slice(0, 4)})` : ''}</option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                  </div>
                ))}
                <p className="text-[11px] text-pool-500">
                  Someone not in the hub at all can be added there by the club; adding from here comes next.
                </p>
              </div>
            )}

            {data.suggestions.length === 0 && data.unmatched.length === 0 && (
              <p className="text-xs text-pool-500">Every swimmer here is already paired.</p>
            )}

            {data.links.some(l => l.in_hub === false) && (
              <p className="text-xs text-amber-300">
                Some paired swimmers are no longer in the hub's list. Unpair them and pair them again.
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
          <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-2">
            <p className="text-sm text-pool-200">
              Paired swimmers take their name, date of birth, F/M, squad and status from the hub. It is read when you open the register, the swimmer list or a swimmer, and once a day.
            </p>
            {status?.last_read?.read_at && (
              <p className="text-xs text-pool-500">Last read {new Date(status.last_read.read_at).toLocaleString()}.</p>
            )}
            {status?.last_read?.error && <p className="text-xs text-amber-300">Last try: {status.last_read.error}</p>}
            <p className="text-xs text-pool-500">
              {status?.squads?.length
                ? `A new swimmer put in ${status.squads.join(', ')} in the hub is added here and paired.`
                : 'New swimmers in the hub are added here once your squads are on the timetable or have a season plan.'}
            </p>
            {status?.last_read?.to_pair?.length > 0 && (
              <div className="text-xs text-amber-300 space-y-0.5">
                <p>New in your squads in the hub, but they look like someone here who is not paired. Read the club list above to pair them:</p>
                {status.last_read.to_pair.map(p => (
                  <p key={p.hub_id} className="text-pool-300">{p.hub_name} ({p.squad}), looks like {p.like}</p>
                ))}
              </div>
            )}
            <button type="button" onClick={refresh} disabled={refreshing || !status?.configured}
              className="w-full rounded-lg bg-pool-700 hover:bg-pool-600 disabled:opacity-50 text-pool-100 text-sm font-semibold px-4 py-2.5">
              {refreshing ? (waking ? 'Waking the server…' : 'Reading the hub…') : 'Bring in from the hub now'}
            </button>
          </div>
        )}

        {status?.changes?.length > 0 && (
          <details className="bg-pool-800 border border-pool-700 rounded-xl">
            <summary className="px-4 py-3 text-sm font-semibold text-pool-100 cursor-pointer select-none">Changed by the hub (latest {status.changes.length})</summary>
            <div className="px-4 pb-3 space-y-1.5">
              {status.changes.map((c, i) => (
                <p key={`${c.at}-${i}`} className="text-sm text-pool-200">
                  <Link to={`/swimmers/${c.swimmer_id}`} className="text-pool-100">{c.swimmer_name}</Link>
                  <span className="text-pool-400">: {changeWords(c)}</span>
                  {c.at && <span className="block text-[10px] text-pool-500">{new Date(c.at).toLocaleString()}</span>}
                </p>
              ))}
            </div>
          </details>
        )}

        {links && links.length > 0 && (
          <details className="bg-pool-800 border border-pool-700 rounded-xl">
            <summary className="px-4 py-3 text-sm font-semibold text-pool-100 cursor-pointer select-none">Paired swimmers ({links.length})</summary>
            <div className="px-4 pb-3 space-y-1.5">
              {links.map(link => (
                <div key={link.swimmer_id} className="flex items-center gap-2 text-sm">
                  <span className="text-pool-100 flex-1 min-w-0 truncate">
                    {link.swimmer_name} <span className="text-pool-500">↔ {link.hub_name || link.hub_id}</span>
                    {/^T\d+$/.test(link.hub_id) && <span className="text-[10px] text-pool-500"> · temporary ID, no Tiref yet</span>}
                  </span>
                  {link.in_hub === false && <span className="text-[10px] text-amber-300">not in the hub</span>}
                  <button type="button" onClick={() => unlink(link.swimmer_id)} className="text-xs text-pool-400">Unpair</button>
                </div>
              ))}
            </div>
          </details>
        )}
      </section>
    </div>
  )
}
