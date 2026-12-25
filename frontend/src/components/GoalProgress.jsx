import { useState } from 'react'
import { norm, progressWords, targetUnit, targetWords } from '../landTraining'

/** How close a land goal is, from the land training the reader can see. Nothing for other goals. */
export default function GoalProgress({ goal, none }) {
  if (!goal.target || !goal.progress) return null
  const { best, percent } = goal.progress
  return (
    <div className="space-y-1">
      <div className="h-2 bg-pool-700" role="img" aria-label={`${percent}% of the target`}>
        <div className="h-full bg-accent-500" style={{ width: `${percent}%` }} />
      </div>
      <p className="text-xs text-pool-400">{targetWords(goal.target)}. {best == null && none ? none : progressWords(goal)}</p>
    </div>
  )
}

const BOX = 'w-full min-w-0 bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100'

/** An exercise and the number to reach, optional. Naming one they've done picks how it's measured. */
export function TargetFields({ value, onChange, options, last = [] }) {
  const t = value || { name: '', measure: 'reps', value: '', reps: '' }
  const known = name => last.find(e => norm(e.name) === norm(name)) || options.presets.find(p => norm(p.name) === norm(name))
  const [asking, setAsking] = useState(false)
  const set = patch => onChange({ ...t, ...patch })
  const rename = name => {
    const match = known(name)
    setAsking(Boolean(name.trim()) && !match)
    set({ name, ...(match ? { measure: match.measure } : {}) })
  }
  return (
    <div className="space-y-2">
      <datalist id="target-exercises">
        {[...new Set([...last.map(e => e.name), ...options.presets.map(p => p.name)])].map(n => <option key={n} value={n} />)}
      </datalist>
      <input value={t.name} list="target-exercises" maxLength={60} onChange={e => rename(e.target.value)} aria-label="Exercise"
        placeholder="Exercise it's about (optional)" className={BOX} />
      {t.name.trim() && (
        <>
          {asking && (
            <select value={t.measure} aria-label="How it's measured" onChange={e => set({ measure: e.target.value })} className={BOX}>
              {options.measures.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          )}
          <div className="flex gap-2">
            <label className="flex-1 min-w-0 text-xs text-pool-400">Aiming for ({targetUnit(t.measure)})
              <input value={t.value} inputMode="decimal" maxLength={8} onChange={e => set({ value: e.target.value })} className={BOX} />
            </label>
            {t.measure === 'weight' && (
              <label className="flex-1 min-w-0 text-xs text-pool-400">For how many reps
                <input value={t.reps} inputMode="numeric" maxLength={3} placeholder="1" onChange={e => set({ reps: e.target.value })} className={BOX} />
              </label>
            )}
          </div>
          <p className="text-xs text-pool-400">It fills in from the land log.</p>
        </>
      )}
    </div>
  )
}

/** The fields as the server takes them; no exercise named means no target. */
export function targetBody(t) {
  if (!t?.name.trim()) return null
  return { name: t.name, measure: t.measure, value: String(t.value).replace(',', '.'), ...(t.measure === 'weight' && t.reps ? { reps: t.reps } : {}) }
}
