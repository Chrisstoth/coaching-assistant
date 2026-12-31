import { useEffect, useState } from 'react'
import { api } from '../api'
import { DEFAULT_LEVEL_NAMES, LEVELS, levelNamesProblem } from '../levelNames'
import { useSessionPresentation } from './SessionPresentationProvider'

const LABELS = { squad: 'Top level', group: 'Within that', sub_group: 'Within that again' }

/**
 * What the club calls squads, groups and sub groups. On its own the coach sets
 * them here; linked to a club hub, leadership sets them in the hub and they
 * show here read-only.
 */
export default function LevelNamesCard() {
  const { settings, refresh } = useSessionPresentation()
  const fromHub = !!settings.level_names_from_hub
  const [names, setNames] = useState({ ...DEFAULT_LEVEL_NAMES, ...(settings.level_names || {}) })
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => { setNames({ ...DEFAULT_LEVEL_NAMES, ...(settings.level_names || {}) }) }, [settings.level_names])

  const save = async () => {
    const problem = levelNamesProblem(names)
    if (problem) { setError(problem); return }
    setSaving(true); setError(''); setMessage('')
    try {
      await api.updateLevelNames(names)
      await refresh()
      setMessage('Names saved.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
      <div>
        <h2 className="text-sm font-semibold">Names</h2>
        <p className="text-xs text-pool-400 mt-1">
          What your club calls its squads, the groups within a squad, and the groups within those. Some clubs call their squads groups; then the groups within them are sub groups.
        </p>
      </div>
      {fromHub ? (
        <>
          <p className="text-sm text-pool-100">{LEVELS.map(level => names[level]).join(' → ')}</p>
          <p className="text-xs text-pool-400">Set by your club's leadership in the club hub, so both apps use the same words.</p>
        </>
      ) : (
        <>
          <div className="grid grid-cols-3 gap-2">
            {LEVELS.map(level => (
              <label key={level} className="block">
                <span className="text-[11px] text-pool-400 block mb-1">{LABELS[level]}</span>
                <input value={names[level] || ''} maxLength={24}
                  onChange={event => setNames({ ...names, [level]: event.target.value })}
                  className="w-full bg-pool-700 border border-pool-600 rounded-lg px-2 py-2 text-sm focus:border-accent-500 focus:outline-none" />
              </label>
            ))}
          </div>
          {(error || message) && <p className={`text-xs ${error ? 'text-red-300' : 'text-green-300'}`}>{error || message}</p>}
          <button type="button" onClick={save} disabled={saving}
            className="bg-pool-700 border border-pool-600 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-40">
            {saving ? 'Saving…' : 'Save names'}
          </button>
        </>
      )}
    </section>
  )
}
