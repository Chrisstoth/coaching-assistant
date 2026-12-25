// Small workings for the swimmer's land training log (docs/design/swimmer-view.md, Land training).
// The server checks everything again (backend/services/swimmer_land.py).

export const MEASURE_FIELDS = {
  weight: [['kg', 'kg', 'decimal'], ['reps', 'reps', 'numeric']],
  reps: [['reps', 'reps', 'numeric']],
  hold: [['seconds', 'secs', 'numeric']],
  distance: [['metres', 'metres', 'numeric'], ['seconds', 'time', 'text']],
  height: [['cm', 'cm', 'decimal']],
}

export const norm = text => String(text || '').trim().split(/\s+/).join(' ').toLowerCase()

/** 1500 -> "25:00". */
export function clock(seconds) {
  const s = Math.round(Number(seconds) || 0)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  const two = n => String(n).padStart(2, '0')
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`
}

/** "25:00" or "1:02:03" -> seconds; null when it isn't a time. Bare numbers are minutes. */
export function parseClock(text) {
  const t = String(text ?? '').trim()
  if (!t) return null
  if (/^\d+(\.\d+)?$/.test(t)) return Math.round(Number(t) * 60)
  if (!/^\d+(:[0-5]?\d){1,2}$/.test(t)) return null
  return t.split(':').reduce((total, part) => total * 60 + Number(part), 0)
}

/** One set in words: "60 kg × 5", "12 reps", "45 s", "5,000 m in 25:00", "48 cm". A land
 * coach can leave the weight to the swimmer, so a set of 5 with none reads "5 reps". */
export function setWords(measure, set) {
  if (measure === 'weight') return set.kg == null || set.kg === '' ? `${set.reps} reps` : `${set.kg} kg × ${set.reps}`
  if (measure === 'reps') return `${set.reps} reps`
  if (measure === 'hold') return `${set.seconds} s`
  if (measure === 'height') return `${set.cm} cm`
  return `${Number(set.metres).toLocaleString('en-GB')} m${set.seconds ? ` in ${clock(set.seconds)}` : ''}`
}

/** Runs of the same set together: "3 × 12 reps · 10 reps". */
export function setsWords(exercise) {
  const runs = []
  for (const set of exercise.sets || []) {
    const words = setWords(exercise.measure, set)
    const last = runs[runs.length - 1]
    if (last?.words === words) last.count += 1
    else runs.push({ words, count: 1 })
  }
  return runs.map(r => (r.count > 1 ? `${r.count} sets of ${r.words}` : r.words)).join(' · ')
}

/** Minutes as people say them: "45 min", "2 h", "3 h 20". */
export function lengthWords(minutes) {
  const h = Math.floor(minutes / 60), m = minutes % 60
  return h ? `${h} h${m ? ` ${String(m).padStart(2, '0')}` : ''}` : `${m} min`
}

let nextKey = 1
export const newKey = () => `k${Date.now().toString(36)}${nextKey++}`

/** Saved numbers as the boxes show them (a distance's time as 25:00). */
function toBoxes(measure, set) {
  const out = {}
  for (const [key] of MEASURE_FIELDS[measure] || []) {
    if (set[key] != null) out[key] = measure === 'distance' && key === 'seconds' ? clock(set[key]) : String(set[key])
  }
  return out
}

export const MAX_SETS = 20
/** Lifts, reps and holds usually come in threes; a run or a jump is one. */
export const blankSets = measure => Array.from({ length: measure === 'distance' || measure === 'height' ? 1 : 3 }, () => ({}))

/** An exercise in the form. While every set is the same it's one row (3 sets, 5 reps,
 * 60 kg); `each` lists them one by one. */
export function exerciseForm(exercise) {
  const measure = exercise?.measure || 'weight'
  const sets = exercise?.sets?.length ? exercise.sets.map(s => toBoxes(measure, s)) : blankSets(measure)
  return {
    key: newKey(), name: exercise?.name || '', measure, sets,
    each: sets.some(s => JSON.stringify(s) !== JSON.stringify(sets[0])),
  }
}

export const isBlank = set => !Object.values(set || {}).some(v => String(v ?? '').trim())

/** One row's worth of change: every set gets the number. */
export const setAll = (sets, key, value) => sets.map(s => ({ ...s, [key]: value }))

/** One more set (the same as the last) or one fewer. */
export function countSets(sets, change) {
  if (change < 0) return sets.length > 1 ? sets.slice(0, -1) : sets
  return sets.length < MAX_SETS ? [...sets, { ...sets[sets.length - 1] }] : sets
}

/** What's in an exercise so far, for its closed line: "3 sets of 60 kg × 5". */
export function formWords(e) {
  const timed = e.measure === 'distance'
  const needed = [{ weight: 'reps', distance: 'metres' }[e.measure] || MEASURE_FIELDS[e.measure][0][0]]
  const full = e.sets.filter(s => needed.every(key => String(s[key] ?? '').trim()))
  if (!full.length) return 'no numbers yet'
  return setsWords({ measure: e.measure, sets: timed ? full.map(s => ({ ...s, seconds: parseClock(s.seconds) })) : full })
}

/** "left shoulder 2/5". */
export function soreWords(s, areas) {
  const area = String(areas[s.area] || s.area).toLowerCase()
  return `${s.side === 'both' ? `${area} (both)` : [s.side, area].filter(Boolean).join(' ')} ${s.level}/5`
}

/** What they did last time on an exercise, by name (and how it's measured, if given). */
export function lastTime(lastSets, name, measure) {
  const key = norm(name)
  if (!key) return null
  return (lastSets || []).find(e => norm(e.name) === key && (!measure || e.measure === measure)) || null
}

export function blankForm(today) {
  return { date: today, part: null, kind: 'gym', title: '', minutes: '', set_by: null, exercises: [], ratings: {}, soreness: [], notes: '', private: false }
}

/** A new session from a routine or an earlier session: its exercises, with the numbers from
 * the last time each was done. How it felt is never carried over. */
export function startFrom(source, lastSets, today) {
  return {
    ...blankForm(today), kind: source.kind, title: source.name || source.title || '',
    minutes: source.minutes ? String(source.minutes) : '', set_by: source.set_by || null,
    exercises: (source.exercises || []).map(e => exerciseForm(lastTime(lastSets, e.name, e.measure) || e)),
  }
}

/** A session their land coach set, ready to log: what was asked for, to change to what they did. */
export function fromSet(set, today) {
  return {
    ...blankForm(today), kind: set.kind, title: set.title || '', minutes: set.minutes ? String(set.minutes) : '',
    set_by: 'land_coach', set_id: set.id, exercises: (set.exercises || []).map(exerciseForm),
  }
}

// ---- a goal tied to an exercise
const BEST = { weight: 'kg', reps: 'reps', hold: 'seconds', distance: 'metres', height: 'cm' }
export const targetUnit = measure => ({ kg: 'kg', reps: 'reps', seconds: 'seconds', metres: 'metres', cm: 'cm' }[BEST[measure]])

/** "Pull-ups: 10 reps", "Squat: 80 kg × 5". */
export const targetWords = t => `${t.name}: ${setWords(t.measure, { [BEST[t.measure]]: t.value, ...(t.measure === 'weight' ? { reps: t.reps || 1 } : {}) })}`

/** What the log says about it: "Best so far 5 reps, 50% of the way". */
export function progressWords(goal) {
  const p = goal.progress
  if (!goal.target || !p) return ''
  if (p.best == null) return 'Nothing logged towards it yet.'
  const best = goal.target.measure === 'weight' ? `${p.best} kg` : setWords(goal.target.measure, { [BEST[goal.target.measure]]: p.best })
  return p.reached ? `Reached: ${best}.` : `Best so far ${best}, ${p.percent}% of the target.`
}

/** A saved session back in the form, to change it. */
export function editForm(session) {
  return {
    date: session.date, part: session.part, kind: session.kind, title: session.title || '',
    minutes: session.minutes ? String(session.minutes) : '', set_by: session.set_by,
    exercises: session.exercises.map(exerciseForm), ratings: { ...session.ratings },
    soreness: session.soreness.map(s => ({ ...s, key: newKey() })), notes: session.notes || '',
    // One nobody else has stays theirs unless they say otherwise
    private: session.private || (!session.shared && !session.seen_by?.length),
  }
}

/** The form as the server takes it. Throws, in words, on a time it can't read. */
export function toBody(form) {
  return {
    date: form.date, part: form.part, kind: form.kind, title: form.title, set_by: form.set_by, notes: form.notes, private: Boolean(form.private),
    ...(form.set_id ? { set_id: form.set_id } : {}),
    minutes: String(form.minutes).trim() || null,
    ratings: Object.fromEntries(Object.entries(form.ratings).filter(([, v]) => v != null)),
    soreness: form.soreness.map(({ area, side, level }) => ({ area, side: side || null, level })),
    // An exercise row they never touched isn't an exercise
    exercises: form.exercises.filter(e => e.name.trim() || e.sets.some(s => !isBlank(s))).map(e => ({
      name: e.name, measure: e.measure,
      sets: e.sets.filter(s => !isBlank(s)).map(s => {
        const out = {}
        for (const [key] of MEASURE_FIELDS[e.measure]) {
          const value = String(s[key] ?? '').trim()
          if (!value) continue
          if (e.measure === 'distance' && key === 'seconds') {
            out[key] = parseClock(value)
            if (out[key] == null) throw new Error(`${e.name || 'That distance'}: write the time like 25:00.`)
          } else out[key] = value.replace(',', '.')
        }
        return out
      }),
    })),
  }
}

/** This week against the four before it, in words; null until there's something to compare
 * on both sides.
 * Weeks with nothing logged count as nothing done. */
export function weekWords(weeks) {
  const now = weeks?.[weeks.length - 1]
  const before = (weeks || []).slice(-5, -1)
  if (!now?.load || before.filter(w => w.load > 0).length < 2) return null
  const usual = before.reduce((sum, w) => sum + w.load, 0) / before.length
  const percent = Math.round((now.load / usual) * 100)
  return { percent, text: `So far this week you're at ${percent}% of your last four weeks' average.` }
}

export function galaWords(gala) {
  if (!gala) return null
  const when = gala.days === 0 ? 'today' : gala.days === 1 ? 'tomorrow'
    : gala.days < 14 ? `in ${gala.days} days` : `in ${Math.round(gala.days / 7)} weeks`
  return `${gala.name}${gala.priority ? ` (${gala.priority})` : ''} is ${when}.`
}

// ---- a half-written session, kept on the phone until it's saved. It goes with the
// sign-in link it was written under, so another swimmer's sign-in never opens it.
const DRAFT = 'lanewatch_land_draft'

export function readDraft(invite, storage = globalThis.localStorage) {
  try {
    const kept = JSON.parse(storage.getItem(DRAFT))
    return invite && kept?.invite === invite && kept.form?.date ? kept.form : null
  } catch { return null }
}

export function keepDraft(invite, form, storage = globalThis.localStorage) {
  try { if (invite) storage.setItem(DRAFT, JSON.stringify({ invite, form })) } catch { /* a full phone: carry on without */ }
}

export function dropDraft(storage = globalThis.localStorage) {
  try { storage.removeItem(DRAFT) } catch { /* nothing kept */ }
}
