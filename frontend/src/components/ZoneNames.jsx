import { useEffect, useState } from 'react'
import { api } from '../api'
import {
  CANONICAL_LABELS, CANONICAL_ZONES, normalisePresentation, zoneNameChoices,
} from '../sessionPresentation'
import { useSessionPresentation } from './SessionPresentationProvider'

// The coach's zone names: what reports, printouts, the register and the staff
// call each kind of work. Picked from the coach's intensity scales (or
// LaneWatch's own), then editable. Underneath, every level keeps a stable
// tracking zone, so changing names never splits the training history.
//
// `builder` is the /session-builder/settings reply (the coach's scales).

const OWN = '__own'

export default function ZoneNames({ builder }) {
  const { refresh } = useSessionPresentation()
  const [form, setForm] = useState(null)
  const [saved, setSaved] = useState(null)       // what is stored, to tell an edit from a pick
  const [checks, setChecks] = useState({})
  const [checking, setChecking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api.getSessionPresentation()
      .then(value => {
        const v = normalisePresentation(value)
        const names = { terminology_name: v.terminology_name, terminology_levels: v.terminology_levels }
        setForm(names)
        setSaved(names)
      })
      .catch(err => setError(err.message))
  }, [])

  const choices = zoneNameChoices(builder)
  if (!form) return error ? <p className="text-xs text-red-300">{error}</p> : <p className="text-xs text-pool-500">Loading your zone names…</p>

  const current = choices.find(c => c.name === form.terminology_name)
  const usual = choices.find(c => c.key === builder?.effort_scale)
  const edited = JSON.stringify(form) !== JSON.stringify(saved)

  const pick = key => {
    setMessage('')
    if (key === OWN) {
      setForm(f => ({ ...f, terminology_name: 'My own zone names' }))
      return
    }
    const choice = choices.find(c => c.key === key)
    if (!choice) return
    if (edited && !window.confirm(`Replace your levels with the ${choice.name} ones? Your unsaved changes will go.`)) return
    setForm({ terminology_name: choice.name, terminology_levels: choice.levels.map(l => ({ ...l })) })
    setChecks({})
  }

  const updateLevel = (index, field, value) => {
    setForm(f => ({ ...f, terminology_levels: f.terminology_levels.map((l, i) => (i === index ? { ...l, [field]: value } : l)) }))
    setChecks({})
  }
  const addLevel = () => setForm(f => ({
    ...f,
    terminology_levels: [...f.terminology_levels, { id: `level-${Date.now()}`, label: '', description: '', colour: '#2563eb', canonical_zone: 'mixed' }],
  }))
  const removeLevel = index => {
    setForm(f => ({ ...f, terminology_levels: f.terminology_levels.filter((_, i) => i !== index) }))
    setChecks({})
  }

  const checkEquivalencies = async () => {
    setChecking(true); setError(''); setMessage('')
    try {
      const result = await api.checkEnergyEquivalencies(form)
      const byId = Object.fromEntries(result.mappings.map(row => [row.id, row]))
      setChecks(byId)
      setForm(f => ({
        ...f,
        terminology_levels: f.terminology_levels.map(l => ({ ...l, canonical_zone: byId[l.id]?.canonical_zone || l.canonical_zone })),
      }))
      setMessage('AI suggestions applied. Review the equivalents, then save.')
    } catch (err) { setError(err.message) }
    setChecking(false)
  }

  const save = async () => {
    setSaving(true); setError(''); setMessage('')
    try {
      // Only the zone names: the club's name, logo and colour are left alone.
      const value = normalisePresentation(await api.updateSessionPresentation({
        terminology_name: form.terminology_name,
        terminology_levels: form.terminology_levels,
      }))
      const names = { terminology_name: value.terminology_name, terminology_levels: value.terminology_levels }
      setForm(names)
      setSaved(names)
      await refresh()
      setMessage('Zone names saved.')
    } catch (err) { setError(err.message) }
    setSaving(false)
  }

  const field = 'bg-pool-700 border border-pool-600 rounded-lg px-3 py-2.5 text-sm text-pool-100 focus:border-accent-500 focus:outline-none'
  return (
    <div className="space-y-3">
      <label className="block">
        <span className="text-xs text-pool-400 block mb-1">Take the names from</span>
        <select value={current ? current.key : OWN} onChange={e => pick(e.target.value)} className={`w-full ${field}`}>
          {choices.map(c => <option key={c.key} value={c.key}>{c.name}</option>)}
          <option value={OWN}>My own names{current ? '' : ` (${form.terminology_name || 'custom'})`}</option>
        </select>
      </label>
      {!current && (
        <label className="block">
          <span className="text-xs text-pool-400 block mb-1">Name for your system</span>
          <input value={form.terminology_name || ''} maxLength={100} onChange={e => setForm(f => ({ ...f, terminology_name: e.target.value }))}
            placeholder="e.g. Our colour zones" className={`w-full ${field}`} />
        </label>
      )}
      {usual && usual.name !== form.terminology_name && (
        <button type="button" onClick={() => pick(usual.key)}
          className="w-full text-left rounded-lg border border-accent-600/40 bg-accent-900/30 px-3 py-2 text-xs text-accent-300">
          Use the {usual.name} names, the same as your usual scale ›
        </button>
      )}

      {(error || message) && (
        <p className={`text-xs ${error ? 'text-red-300' : 'text-green-300'}`}>{error || message}</p>
      )}

      <div className="space-y-3">
        {form.terminology_levels.map((level, index) => {
          const check = checks[level.id]
          return (
            <div key={level.id || index} className="bg-pool-700 border border-pool-600 rounded-xl p-3 space-y-2" style={{ borderLeftColor: level.colour, borderLeftWidth: 4 }}>
              <div className="grid grid-cols-[42px_1fr_auto] gap-2 items-center">
                <input type="color" value={level.colour || '#2563eb'} onChange={e => updateLevel(index, 'colour', e.target.value)}
                  aria-label={`${level.label || `Level ${index + 1}`} colour`} className="w-10 h-10 rounded bg-transparent border-0 p-0" />
                <input value={level.label || ''} onChange={e => updateLevel(index, 'label', e.target.value)} placeholder={`Level ${index + 1} name`}
                  className="min-w-0 bg-pool-600 border border-pool-500 rounded-lg px-3 py-2 text-sm focus:border-accent-500 focus:outline-none" />
                <button type="button" onClick={() => removeLevel(index)} aria-label={`Remove ${level.label || `level ${index + 1}`}`}
                  className="text-pool-500 hover:text-red-300 px-2 text-lg">×</button>
              </div>
              <textarea value={level.description || ''} onChange={e => updateLevel(index, 'description', e.target.value)} rows={2}
                placeholder="What this level means: pace, rest, feel, duration, purpose…"
                className="w-full bg-pool-600 border border-pool-500 rounded-lg px-3 py-2 text-xs leading-relaxed resize-none focus:border-accent-500 focus:outline-none" />
              <label className="flex items-center gap-2">
                <span className="text-[11px] text-pool-500 shrink-0">Tracking equivalent</span>
                <select value={level.canonical_zone || 'mixed'} onChange={e => updateLevel(index, 'canonical_zone', e.target.value)}
                  className="flex-1 min-w-0 bg-pool-600 border border-pool-500 rounded-lg px-2 py-1.5 text-xs focus:outline-none">
                  {CANONICAL_ZONES.map(zone => <option key={zone} value={zone}>{CANONICAL_LABELS[zone]}</option>)}
                </select>
              </label>
              {check && <p className="text-[11px] text-teal-300">AI check · {check.confidence} confidence — {check.reason}</p>}
            </div>
          )
        })}
      </div>

      <button type="button" onClick={addLevel} className="w-full border border-dashed border-pool-500 rounded-lg py-2 text-xs font-semibold text-pool-300">+ Add a level</button>
      <button type="button" onClick={checkEquivalencies} disabled={checking || !form.terminology_levels.length}
        className="w-full bg-teal-900/30 border border-teal-700/50 text-teal-300 rounded-lg py-2.5 text-xs font-semibold disabled:opacity-40">
        {checking ? 'Checking definitions…' : 'AI check tracking equivalents'}
      </button>
      <p className="text-[11px] text-pool-500 leading-relaxed">
        The check is a suggestion, not a lock. “Mixed” suits a level that deliberately spans several tracking zones.
      </p>
      <button type="button" onClick={save} disabled={saving || !edited || form.terminology_levels.some(l => !String(l.label || '').trim())}
        className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-xl py-3 font-semibold text-sm">
        {saving ? 'Saving…' : edited ? 'Save zone names' : 'Zone names saved'}
      </button>
    </div>
  )
}
