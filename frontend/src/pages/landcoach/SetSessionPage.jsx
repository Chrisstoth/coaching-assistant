// Setting a land session, for one swimmer or several of theirs. The same exercise rows the
// swimmer logs with, so what's set is what they fill in.
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { land } from '../../landCoachApi'
import { blankForm, exerciseForm, toBody } from '../../landTraining'
import { Exercise } from '../swimmer/LandForm'
import { Card, Loading } from '../swimmer/ui'
import { RightNow } from './LandCoachSwimmer'
import useLand from './useLand'

const BOX = 'w-full min-w-0 bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100'
const today = () => new Date().toLocaleDateString('en-CA')

export default function SetSessionPage() {
  const { id, setId } = useParams()
  const { data, error } = useLand(() => Promise.all([land.swimmer(id), land.swimmers()]), [id])
  if (!data) return <Loading error={error} />
  const [swimmer, { swimmers }] = data
  const set = setId ? swimmer.sets.find(s => String(s.id) === setId && s.mine && s.status === 'open') : null
  if (setId && !set) return <Loading error="That session has been done, skipped or taken off." />
  return <Form key={setId || 'new'} swimmer={swimmer} others={swimmers.filter(s => s.id !== swimmer.id)} set={set} />
}

function Form({ swimmer, others, set }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [form, setForm] = useState(() => (set ? {
    ...blankForm(set.date || ''), kind: set.kind, title: set.title, minutes: set.minutes ? String(set.minutes) : '',
    exercises: set.exercises.map(exerciseForm), note: set.note || '',
  } : { ...blankForm(params.get('date') || ''), note: '' }))
  const [also, setAlso] = useState([])
  const [editing, setEditing] = useState(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const change = patch => setForm(f => ({ ...f, ...patch }))
  const { options, last_sets: last } = swimmer
  const back = `/land-coach/s/${swimmer.id}/land`

  const add = () => {
    const fresh = exerciseForm()
    change({ exercises: [...form.exercises, fresh] })
    setEditing(fresh.key)
  }
  const save = async () => {
    setProblem('')
    setBusy(true)
    try {
      const { exercises, minutes } = toBody(form)
      const body = { date: form.date || null, kind: form.kind, title: form.title, minutes, exercises, note: form.note }
      if (set) await land.changeSet(set.id, body)
      else await land.addSets({ ...body, swimmer_ids: [swimmer.id, ...also] })
      navigate(back, { replace: true })
    } catch (err) {
      setProblem(err instanceof TypeError ? 'No signal just now. Nothing was sent: try again in a bit.' : err.message)
      setBusy(false)
    }
  }

  return (
    <>
      <Link to={back} className="px-1 text-sm font-bold text-accent-400">‹ {swimmer.name}</Link>
      <h1 className="px-1 text-xl font-extrabold text-pool-100">{set ? 'Change the session' : `Set a session for ${swimmer.name.split(' ')[0]}`}</h1>
      <RightNow notes={swimmer.right_now} />
      <Card>
        <input value={form.title} maxLength={60} aria-label="Name" onChange={e => change({ title: e.target.value })} placeholder="Name, e.g. Pull day" className={BOX} />
        <div className="grid grid-cols-2 gap-2">
          <label className="min-w-0 text-xs text-pool-400">Kind
            <select value={form.kind} onChange={e => change({ kind: e.target.value })} className={BOX}>
              {options.kinds.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </label>
          <label className="min-w-0 text-xs text-pool-400">Minutes
            <input inputMode="numeric" value={form.minutes} maxLength={3} placeholder="e.g. 45" className={BOX}
              onChange={e => change({ minutes: e.target.value.replace(/\D/g, '') })} />
          </label>
        </div>
        <label className="block text-xs text-pool-400">Day (leave empty for any day)
          <input type="date" value={form.date} min={set ? undefined : today()} onChange={e => change({ date: e.target.value })} className={BOX} />
        </label>
      </Card>
      <Card title="Exercises">
        <datalist id="land-exercises">
          {[...new Set([...last.map(e => e.name), ...options.presets.map(p => p.name)])].map(n => <option key={n} value={n} />)}
        </datalist>
        {form.exercises.map(e => (
          <Exercise key={e.key} exercise={e} last={last} options={options} open={editing === e.key}
            onToggle={() => setEditing(editing === e.key ? null : e.key)}
            onChange={patch => change({ exercises: form.exercises.map(x => (x.key === e.key ? { ...x, ...patch } : x)) })}
            onRemove={() => change({ exercises: form.exercises.filter(x => x.key !== e.key) })} />
        ))}
        <button type="button" onClick={add} className="desk-btn desk-btn--sm w-full border-dashed">+ Add an exercise</button>
        {form.exercises.some(e => e.measure === 'weight') && <p className="text-xs text-pool-400">Leave kg empty to let them pick the weight.</p>}
      </Card>
      <Card title="How to do it">
        <textarea value={form.note} maxLength={280} rows={3} aria-label="How to do it" onChange={e => change({ note: e.target.value })}
          placeholder="Tempo, rest, what to look out for" className={`${BOX} resize-none`} />
        <p className="text-xs text-pool-400">About the training only: this isn&apos;t for messages. Their coach sees it too.</p>
      </Card>
      {!set && others.length > 0 && (
        <Card title="Same session for">
          {others.map(o => (
            <label key={o.id} className="flex items-center gap-3 text-sm text-pool-100">
              <input type="checkbox" checked={also.includes(o.id)} className="h-5 w-5"
                onChange={() => setAlso(also.includes(o.id) ? also.filter(x => x !== o.id) : [...also, o.id])} />
              {o.name}
            </label>
          ))}
        </Card>
      )}
      {problem && <p className="px-1 text-sm text-red-400" role="alert">{problem}</p>}
      <button type="button" onClick={save} disabled={busy} className="desk-btn desk-btn--primary w-full">
        {busy ? 'Saving…' : set ? 'Save changes' : also.length ? `Set it for ${also.length + 1} swimmers` : 'Set it'}
      </button>
    </>
  )
}
