// Logging one land session (docs/design/swimmer-view.md, Land training). Kept to about
// one phone screen: what's worth having every time is at the top, the rest is one line
// each until it's tapped, and Save never scrolls away.
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { getInvite, me } from '../../swimmerApi'
import { dayLabel } from '../../swimmerView'
import {
  MAX_SETS, MEASURE_FIELDS, blankForm, blankSets, countSets, dropDraft, editForm, exerciseForm, formWords, fromSet, isBlank,
  keepDraft, lastTime, newKey, readDraft, setAll, setsWords, soreWords, startFrom, toBody,
} from '../../landTraining'
import { LAND_RATINGS, ratingsText } from './ratings'
import { Card, Loading, RatingSlider, useMine } from './ui'

const HOME = '/me/training/land'
const BOX = 'w-full min-w-0 bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100'
const TIGHT = BOX.replace('px-3', 'px-2')
const FEEL = LAND_RATINGS.filter(([key]) => key !== 'effort')
const today = () => new Date().toLocaleDateString('en-CA')

const Back = () => <Link to={HOME} className="inline-flex items-center px-1 text-sm font-bold text-accent-400">‹ Land training</Link>

export function LandForm() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const { data, error } = useMine(() => me.land())
  if (!data) return <Loading error={error} />
  if (data.hidden) return <><Back /><Loading>A preview can&apos;t log land training.</Loading></>
  const session = id ? data.sessions.find(s => s.id === Number(id)) : null
  if (id && !session) return <><Back /><Loading error="That session isn't in your last 60." /></>
  const set = id ? null : data.sets.find(s => String(s.id) === String(params.get('set') || readDraft(getInvite())?.set_id))
  return <Form key={id || 'new'} data={data} session={session} set={set} />
}

function Form({ data, session, set }) {
  const navigate = useNavigate()
  const { options, last_sets: last, routines, sessions, sharing, land_coaches: landCoaches } = data
  const [draft] = useState(() => {
    const kept = session ? null : readDraft(getInvite())
    return set && kept?.set_id !== set.id ? null : kept
  })
  const [form, setForm] = useState(() => (session ? editForm(session) : draft || (set ? fromSet(set, today()) : blankForm(today()))))
  const goesTo = [sharing.land && 'your coach', ...landCoaches].filter(Boolean)
  const [touched, setTouched] = useState(Boolean(draft))
  const [open, setOpen] = useState(null)          // which part is open: one at a time
  const [editing, setEditing] = useState(null)    // which exercise is open
  const [problem, setProblem] = useState('')
  const [held, setHeld] = useState(false)
  const [busy, setBusy] = useState(false)
  const change = patch => { setTouched(true); setForm(f => ({ ...f, ...patch })) }

  // Kept on the phone as they go, so a lost signal in the gym doesn't lose it
  useEffect(() => { if (!session && touched && !held) keepDraft(getInvite(), form) }, [form, session, touched, held])

  const fillFrom = source => {
    if (touched && !window.confirm('Start again from this one? What you\'ve filled in goes.')) return
    setTouched(true)
    setForm({ ...startFrom(source, last, form.date), part: form.part, private: form.private, set_id: form.set_id })
    setEditing(null)
    setOpen('exercises')
  }
  const clear = () => {
    if (!window.confirm('Clear what you\'ve filled in?')) return
    dropDraft()
    setTouched(false)
    setOpen(null)
    setForm(blankForm(today()))
  }
  const addExercise = () => {
    const fresh = exerciseForm()
    change({ exercises: [...form.exercises, fresh] })
    setEditing(fresh.key)
  }

  const save = async () => {
    setProblem('')
    setBusy(true)
    try {
      const body = toBody(form)
      const saved = session ? await me.changeLand(session.id, body) : await me.addLand(body)
      if (!session) dropDraft()
      if (!saved.held_because?.length) { navigate(HOME, { replace: true }); return }
      setHeld(true)
      setProblem(`Saved, but kept just for you because it has ${saved.held_because.join(', ')}. Nobody else sees this version.`)
    } catch (err) {
      setProblem(err instanceof TypeError ? 'No signal just now. What you\'ve typed is still here: try again in a bit.' : err.message)
    }
    setBusy(false)
  }

  const sources = [...routines.map(r => [`r${r.id}`, r.name, r]),
    ...sessions.filter(s => s.exercises.length).slice(0, 1).map(s => [`s${s.id}`, `Same as ${dayLabel(s.date)}`, s])]
  const areas = Object.fromEntries(options.areas), setBy = Object.fromEntries(options.set_by)
  const fold = name => ({ open: open === name, onToggle: () => setOpen(open === name ? null : name) })

  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <Back />
        {!session && touched && !held && <button type="button" onClick={clear} className="px-1 text-xs text-pool-400 underline">Clear it</button>}
      </div>

      {form.set_id && set && (
        <p className="px-1 text-sm text-pool-200"><b className="text-pool-100">{set.title}</b>, set by {set.by}. Change anything you did differently.{set.note && <span className="block text-pool-300">{set.note}</span>}</p>
      )}
      {!session && !form.set_id && sources.length > 0 && (
        <div className="flex items-center gap-1.5 overflow-x-auto" role="group" aria-label="Start from">
          <span className="shrink-0 px-1 text-xs text-pool-400">Start from</span>
          {sources.map(([key, label, source]) => (
            <button key={key} type="button" onClick={() => fillFrom(source)} className="desk-btn desk-btn--sm px-3 whitespace-nowrap">{label}</button>
          ))}
        </div>
      )}

      <Card>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-pool-400 min-w-0">Day
            <input type="date" value={form.date} max={today()} onChange={e => e.target.value && change({ date: e.target.value })} className={BOX} />
          </label>
          <label className="text-xs text-pool-400 min-w-0">When
            <select value={form.part || ''} onChange={e => change({ part: e.target.value || null })} className={BOX}>
              <option value="">Not said</option>
              {options.parts.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </label>
          <label className="text-xs text-pool-400 min-w-0">Kind
            <select value={form.kind} onChange={e => change({ kind: e.target.value })} className={BOX}>
              {options.kinds.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </label>
          <label className="text-xs text-pool-400 min-w-0">Minutes
            <input inputMode="numeric" value={form.minutes} maxLength={3} placeholder="e.g. 45" className={BOX}
              onChange={e => change({ minutes: e.target.value.replace(/\D/g, '') })} />
          </label>
        </div>
        <RatingSlider label="Effort" value={form.ratings.effort ?? null} onChange={v => change({ ratings: { ...form.ratings, effort: v } })} />
      </Card>

      <Card>
        {/* One child, so the lines sit together without the card's gaps */}
        <div>
        <Fold title="Exercises" summary={form.exercises.map(e => e.name.trim()).filter(Boolean).join(', ')} {...fold('exercises')}>
          <datalist id="land-exercises">
            {[...new Set([...last.map(e => e.name), ...options.presets.map(p => p.name)])].map(n => <option key={n} value={n} />)}
          </datalist>
          {form.exercises.map(e => (
            <Exercise key={e.key} exercise={e} last={last} options={options} open={editing === e.key}
              onToggle={() => setEditing(editing === e.key ? null : e.key)}
              onChange={patch => change({ exercises: form.exercises.map(x => (x.key === e.key ? { ...x, ...patch } : x)) })}
              onRemove={() => change({ exercises: form.exercises.filter(x => x.key !== e.key) })} />
          ))}
          <button type="button" onClick={addExercise} className="desk-btn desk-btn--sm w-full border-dashed">+ Add an exercise</button>
        </Fold>
        <Fold title="How it felt" summary={ratingsText(form.ratings, FEEL)} {...fold('felt')}>
          {FEEL.map(([key, label, hint]) => (
            <RatingSlider key={key} label={label} hint={hint} value={form.ratings[key] ?? null}
              onChange={v => change({ ratings: { ...form.ratings, [key]: v } })} />
          ))}
        </Fold>
        <Fold title="Anything sore" summary={form.soreness.filter(s => s.area && s.level).map(s => soreWords(s, areas)).join(', ')} {...fold('sore')}>
          <Soreness rows={form.soreness} areas={options.areas} shared={sharing.land && !form.private} onChange={soreness => change({ soreness })} />
        </Fold>
        <Fold title="Notes" summary={form.notes.trim()} {...fold('notes')}>
          <textarea value={form.notes} maxLength={500} rows={3} aria-label="Notes" onChange={e => change({ notes: e.target.value })}
            placeholder="How it went, what to change next time" className={`${BOX} resize-none`} />
        </Fold>
        <Fold title="Name, and who set it" summary={[form.title.trim(), setBy[form.set_by]].filter(Boolean).join(' · ')} {...fold('name')}>
          <input value={form.title} maxLength={60} aria-label="Name" onChange={e => change({ title: e.target.value })} placeholder="Name, e.g. Leg day" className={BOX} />
          <select value={form.set_by || ''} aria-label="Who set it" onChange={e => change({ set_by: e.target.value || null })} className={BOX}>
            <option value="">Who set it?</option>
            {options.set_by.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </Fold>
        </div>
      </Card>

      <div className="sticky z-10 -mb-12 space-y-2 border border-pool-700 bg-pool-900 p-2" style={{ bottom: 'calc(3.25rem + env(safe-area-inset-bottom))' }}>
        {problem && <p className={`px-1 text-sm ${held ? 'text-amber-400' : 'text-red-400'}`} role="alert">{problem}</p>}
        {held
          ? <button type="button" onClick={() => navigate(HOME, { replace: true })} className="desk-btn w-full">OK</button>
          : (
            <div className="flex items-center gap-3">
              {goesTo.length > 0 && (
                <label className="flex min-w-0 flex-1 items-center gap-2 px-1">
                  <input type="checkbox" checked={form.private} onChange={e => change({ private: e.target.checked })} className="w-5 h-5 shrink-0" />
                  <span className="min-w-0 leading-tight">
                    <span className="block text-sm font-semibold text-pool-100">Just for me</span>
                    <span className="block text-[11px] text-pool-400">
                      {form.private ? 'Not shared' : `Goes to ${goesTo.join(' and ')}${sharing.land_ai ? ', facts to your coach\'s AI' : ''}`}
                    </span>
                  </span>
                </label>
              )}
              <button type="button" onClick={save} disabled={busy} className="desk-btn desk-btn--primary flex-1">{busy ? 'Saving…' : session ? 'Save changes' : 'Save session'}</button>
            </div>
          )}
      </div>
    </>
  )
}

/** One line until it's tapped, showing what's in it. */
export function Fold({ title, summary, open, onToggle, children }) {
  return (
    <div className="border-t border-pool-700 first:border-t-0">
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full min-h-[44px] items-center justify-between gap-3 text-left">
        <span className="shrink-0 text-sm font-semibold text-pool-100">{title}</span>
        <span className={`min-w-0 truncate text-xs ${summary && !open ? 'text-pool-200' : 'font-bold text-accent-400'}`}>{open ? 'Close' : summary || 'Add'}</span>
      </button>
      {open && <div className="space-y-2 pb-3">{children}</div>}
    </div>
  )
}

function Soreness({ rows, areas, shared, onChange }) {
  const set = (key, patch) => onChange(rows.map(s => (s.key === key ? { ...s, ...patch } : s)))
  return (
    <>
      {rows.map(s => (
        <div key={s.key} className="space-y-2">
          <div className="flex items-center gap-2">
            <select value={s.area} aria-label="Where" onChange={e => set(s.key, { area: e.target.value })} className={BOX}>
              <option value="">Where?</option>
              {areas.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            <select value={s.side || ''} aria-label="Which side" onChange={e => set(s.key, { side: e.target.value || null })} className={BOX}>
              <option value="">Side?</option>
              <option value="left">Left</option><option value="right">Right</option><option value="both">Both</option>
            </select>
            <button type="button" onClick={() => onChange(rows.filter(x => x.key !== s.key))} className="h-11 w-8 shrink-0 text-lg text-pool-400" aria-label="Remove this sore place">×</button>
          </div>
          <div className="flex gap-1.5" role="group" aria-label="How sore, 1 to 5">
            {[1, 2, 3, 4, 5].map(n => (
              <button key={n} type="button" onClick={() => set(s.key, { level: n })} aria-pressed={s.level === n}
                className={`desk-btn desk-btn--sm flex-1 px-0 ${s.level === n ? 'desk-btn--primary' : ''}`}>{n}</button>
            ))}
          </div>
        </div>
      ))}
      {rows.length > 0 && <p className="text-xs text-pool-400">1 = a bit stiff · 5 = it stopped me</p>}
      {rows.some(s => s.level >= 4) && (
        <p className="text-sm text-amber-400">
          That sounds sore. Speak to your coach or a physio before you train on it. {shared
            ? 'Your coach can read this, but the app doesn\'t alert them.' : 'The app doesn\'t tell anyone for you.'}
        </p>
      )}
      <button type="button" onClick={() => onChange([...rows, { key: newKey(), area: '', side: null, level: null }])}
        className="desk-btn desk-btn--sm w-full border-dashed">+ Add somewhere sore</button>
    </>
  )
}

/** One exercise: a line saying what's in it and, when open, one row for all its sets. */
export function Exercise({ exercise: e, last, options, open, onToggle, onChange, onRemove }) {
  const known = name => lastTime(last, name) || options.presets.find(p => p.name.toLowerCase() === name.trim().toLowerCase())
  const [asking, setAsking] = useState(!known(e.name))      // how it's measured: only asked when we can't tell
  const before = lastTime(last, e.name, e.measure)
  const fields = MEASURE_FIELDS[e.measure]
  const blank = e.sets.every(isBlank)
  const rename = name => {
    const match = known(name)
    if (match && blank) {
      setAsking(false)
      onChange({ name, measure: match.measure, sets: blankSets(match.measure), each: false })
    } else onChange({ name })
  }
  const box = ([key, unit, mode], value, label, onValue) => (
    <label key={key} className="min-w-0 flex-1 text-xs text-pool-400">{unit}
      <input value={value ?? ''} inputMode={mode} maxLength={8} aria-label={label} onChange={ev => onValue(ev.target.value)} className={TIGHT}
        placeholder={key === 'seconds' && e.measure === 'distance' ? '25:00' : ''} />
    </label>
  )

  if (!open) {
    return (
      <button type="button" onClick={onToggle} aria-expanded={false} className="flex w-full min-h-[44px] items-center justify-between gap-3 border border-pool-700 px-3 py-1 text-left">
        <span className="min-w-0 leading-tight">
          <span className="block truncate text-sm font-semibold text-pool-100">{e.name || 'Exercise'}</span>
          <span className="block truncate text-xs text-pool-400">{formWords(e)}</span>
        </span>
        <span className="shrink-0 text-xs font-bold text-accent-400">Change</span>
      </button>
    )
  }
  const link = 'min-h-[32px] text-pool-400 underline'
  return (
    <div className="space-y-2 border border-pool-600 p-3">
      <input value={e.name} list="land-exercises" maxLength={60} onChange={ev => rename(ev.target.value)} placeholder="Exercise, e.g. Squat" aria-label="Exercise" className={BOX} />
      {asking && (
        <select value={e.measure} aria-label="How it's measured" className={BOX}
          onChange={ev => onChange({ measure: ev.target.value, ...(blank ? { sets: blankSets(ev.target.value), each: false } : {}) })}>
          {options.measures.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
      )}
      {before && blank && (
        <button type="button" onClick={() => { const { sets, each } = exerciseForm(before); onChange({ sets, each }) }} className="block text-left text-xs text-pool-400">
          Last time: {setsWords(before)} · <span className="font-semibold text-accent-400 underline">use these</span>
        </button>
      )}
      {before && !blank && e.measure === 'weight' && e.sets.every(s => !s.kg) && <p className="text-xs text-pool-400">Last time: {setsWords(before)}</p>}
      {e.each ? e.sets.map((s, i) => (
        <div key={i} className="flex items-end gap-2">
          <span className="w-9 shrink-0 pb-3 text-xs text-pool-400">Set {i + 1}</span>
          {fields.map(f => box(f, s[f[0]], `Set ${i + 1} ${f[1]}`, v => onChange({ sets: e.sets.map((x, n) => (n === i ? { ...x, [f[0]]: v } : x)) })))}
          <button type="button" onClick={() => onChange({ sets: e.sets.filter((_, n) => n !== i) })} disabled={e.sets.length === 1}
            className="h-11 w-7 shrink-0 text-lg text-pool-400 disabled:opacity-30" aria-label={`Remove set ${i + 1}`}>×</button>
        </div>
      )) : (
        <div className="flex items-end gap-2">
          <div className="shrink-0 text-xs text-pool-400">sets
            <div className="flex items-center" role="group" aria-label="How many sets">
              <button type="button" onClick={() => onChange({ sets: countSets(e.sets, -1) })} disabled={e.sets.length === 1} className="desk-btn w-9 px-0 text-lg" aria-label="One fewer set">−</button>
              <b className="w-7 text-center text-sm text-pool-100" aria-live="polite">{e.sets.length}</b>
              <button type="button" onClick={() => onChange({ sets: countSets(e.sets, 1) })} disabled={e.sets.length >= MAX_SETS} className="desk-btn w-9 px-0 text-lg" aria-label="One more set">+</button>
            </div>
          </div>
          {fields.map(f => box(f, e.sets[0][f[0]], f[1], v => onChange({ sets: setAll(e.sets, f[0], v) })))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        {e.each
          ? <button type="button" onClick={() => onChange({ sets: countSets(e.sets, 1) })} className={link}>+ Another set</button>
          : <button type="button" onClick={() => onChange({ each: true })} className={link}>Sets differed</button>}
        {!asking && <button type="button" onClick={() => setAsking(true)} className={link}>Change units</button>}
        <button type="button" onClick={onRemove} className={link} aria-label={`Remove ${e.name || 'exercise'}`}>Remove</button>
        <button type="button" onClick={onToggle} className="ml-auto min-h-[32px] font-bold text-accent-400">Done</button>
      </div>
    </div>
  )
}
