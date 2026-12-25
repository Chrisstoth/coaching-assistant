// Notes, trackers, sharing and the guide on the swimmer side (docs/design/swimmer-view.md).
// A note can sit on anything the swimmer sees. It's theirs: it reaches the coach only
// when a sharing agreement is on, and never when marked "just for me".
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { isPreview, me, signOut } from '../../swimmerApi'
import { dayLabel } from '../../swimmerView'
import { dropDraft } from '../../landTraining'
import { Card, Chips, Loading, PageHead, useMine } from './ui'
import LandCoachCard from './SwimmerLandCoach'
import { MEET_RATINGS, SESSION_RATINGS, SWIM_RATINGS, ratingsText } from './ratings'

const RATINGS_FOR = { session: SESSION_RATINGS, meet: MEET_RATINGS, swim: SWIM_RATINGS }

export const KIND_NAMES = { line: 'Set', session: 'Session', swim: 'Race', meet: 'Meet', week: 'Week', day: 'Day' }
const TRACKER_KINDS = [['time', 'A time'], ['number', 'A number'], ['scale', '1 to 10'], ['yesno', 'Yes / no'], ['words', 'A few words']]
const when = iso => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '')

// ---------------------------------------------------------------- the guide

export function NotesGuideText({ needsParent = false }) {
  const parts = [
    ['Notes on anything', 'Tap a line of a session sheet, a race in Times or Racing, a week or a meet in your Plan, or a week or session in your Load, and write a note on it.'],
    ['Track what you want', 'Make a tracker: a time, a number, a 1 to 10, yes or no, or a few words. Log it with any note and it builds a chart. Notes on the same set or the same event show side by side.'],
    ['Yours, unless you choose', `Your notes are yours. Sharing with your coach is off. You can turn it on in Settings, and it only starts once your coach accepts${needsParent ? ' and a parent agrees' : ''}.`],
    ['What your coach would see', 'Only notes written while sharing is on, and tracker values if you share those too. Never a note you mark "just for me". Your coach can read them but can\'t reply here: talk at a session.'],
    ['Land training', 'Gym and other land sessions work the same way, with their own switch. A second switch says whether your coach\'s AI staff may use the facts.'],
    ['Stop any time', 'Turn it off in Settings and nothing new goes. What was already shared stays with your coach.'],
    ['Never messages', 'Anything that reads like a message (a phone number, a link, "message me") is never shared.'],
  ]
  return (
    <div className="space-y-3">
      {parts.map(([title, text]) => (
        <div key={title}>
          <p className="font-bold text-pool-100">{title}</p>
          <p className="text-sm text-pool-300 leading-relaxed">{text}</p>
        </div>
      ))}
    </div>
  )
}

/** Shown once, the first time they open the app; put away for good on the server. */
export function GuideOverlay({ needsParent, onDone }) {
  const [busy, setBusy] = useState(false)
  const done = async () => {
    setBusy(true)
    await me.guideSeen().catch(() => {})
    onDone()
  }
  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-end sm:items-center justify-center" role="dialog" aria-modal="true" aria-label="Notes and sharing guide">
      <div className="w-full max-w-lg max-h-[90vh] overflow-y-auto bg-pool-900 border border-pool-700 p-5 space-y-4">
        <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">New · notes and trackers</p>
        <NotesGuideText needsParent={needsParent} />
        <p className="text-xs text-pool-400">You can read this again any time in Settings.</p>
        <button type="button" disabled={busy} onClick={done} className="desk-btn desk-btn--primary w-full">Got it</button>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- one note

function Badge({ note }) {
  const [text, tone] = note.held ? ['Kept just for you: it reads like a message', 'text-red-300']
    : note.shared ? ['Shared with your coach', 'text-accent-400']
      : note.private ? ['Just for you', 'text-pool-400'] : ['Only you', 'text-pool-400']
  return <span className={`text-[11px] font-semibold ${tone}`}>{text}</span>
}

export function NoteItem({ note, onDeleted, showWhat = false }) {
  const preview = isPreview()
  const remove = async () => {
    const ask = note.shared
      ? 'Delete this note? Your coach keeps what was already shared with them.'
      : 'Delete this note?'
    if (!window.confirm(ask)) return
    await me.deleteNote(note.id).catch(err => alert(err.message))
    onDeleted?.()
  }
  return (
    <div className="py-2 border-t border-pool-700 first:border-t-0 space-y-1">
      {showWhat && (
        <p className="text-xs text-pool-400">
          <b className="text-pool-200">{KIND_NAMES[note.kind] || 'Note'}</b> · {note.label}{note.context ? ` · ${note.context}` : ''}
        </p>
      )}
      {Object.keys(note.ratings || {}).length > 0 && (
        <p className="text-xs text-pool-200">{ratingsText(note.ratings, RATINGS_FOR[note.kind] || [])}</p>
      )}
      {note.text && <p className="text-sm text-pool-100 whitespace-pre-line">{note.text}</p>}
      {note.values.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {note.values.map(v => (
            <span key={v.tracker_id} className="text-xs px-2 py-0.5 bg-pool-800 border border-pool-600 text-pool-200">
              {v.tracker} <b>{v.value}</b>
            </span>
          ))}
        </div>
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] text-pool-400">{when(note.created_at)}{!preview && <> · <Badge note={note} /></>}</span>
        {!preview && <button type="button" onClick={remove} className="text-[11px] text-pool-400 underline">Delete</button>}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- adding a note

function ValueInput({ tracker, value, onChange }) {
  const box = 'w-full bg-pool-800 border border-pool-600 px-2 py-2 text-sm text-pool-100'
  if (tracker.kind === 'yesno') {
    return (
      <div className="flex gap-2">
        {[['yes', 'Yes'], ['no', 'No']].map(([k, label]) => (
          <button key={k} type="button" onClick={() => onChange(k)} aria-pressed={value === k}
            className={`desk-btn desk-btn--sm flex-1 ${value === k ? 'desk-btn--primary' : ''}`}>{label}</button>
        ))}
      </div>
    )
  }
  return (
    <input value={value ?? ''} onChange={e => onChange(e.target.value)} className={box}
      inputMode={tracker.kind === 'number' ? 'decimal' : tracker.kind === 'scale' ? 'numeric' : 'text'}
      placeholder={{ time: 'e.g. 1:12.5', scale: '1 to 10', number: `a number${tracker.unit ? ` (${tracker.unit})` : ''}` }[tracker.kind] || 'a few words'}
      maxLength={tracker.kind === 'words' ? 120 : tracker.kind === 'scale' ? 2 : 12} aria-label={tracker.name} />
  )
}

/** The bottom sheet for one thing: its notes, the same set or event elsewhere, and a new note. */
export function NoteSheet({ kind, refObj, onClose, onChange }) {
  const preview = isPreview()
  const [subject, setSubject] = useState(null)
  const [list, setList] = useState(null)
  const [setup, setSetup] = useState(null)
  const [text, setText] = useState('')
  const [values, setValues] = useState({})
  const [justMe, setJustMe] = useState(false)
  const [error, setError] = useState('')
  const [held, setHeld] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = async s => setList(await me.notes({ key: s.key, match: s.match || undefined }))
  useEffect(() => {
    let live = true
    me.describe(kind, refObj).then(s => {
      if (!live) return
      setSubject(s)
      load(s).catch(err => setError(err.message))
    }).catch(err => setError(err.message))
    if (!preview) {
      Promise.all([me.settings(), me.trackers()]).then(([settings, trackers]) => live && setSetup({ settings, trackers }))
        .catch(() => {})
    }
    return () => { live = false }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setError('')
    setHeld(false)
    setBusy(true)
    try {
      const picked = Object.entries(values).filter(([, v]) => v !== '' && v != null)
        .map(([id, value]) => ({ tracker_id: Number(id), value }))
      const res = await me.addNote({ kind, ref: refObj, text, private: justMe, values: picked })
      setHeld(res.held_because.length > 0)
      setText('')
      setValues({})
      setJustMe(false)
      await load(subject)
      onChange?.()
    } catch (err) { setError(err.message) }
    setBusy(false)
  }

  const trackers = (setup?.trackers.trackers || []).filter(t => !t.archived)
  const sharing = setup?.settings.sharing
  const alikeTitle = kind === 'swim' ? 'Same event, other races' : 'Same set, other days'

  return (
    <div className="fixed inset-0 z-40 bg-black/60 flex items-end justify-center" role="dialog" aria-modal="true" aria-label="Notes" onClick={onClose}>
      <div className="w-full max-w-lg max-h-[88vh] overflow-y-auto bg-pool-900 border-t border-pool-600 p-4 pb-8 space-y-3" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-pool-400">{KIND_NAMES[kind]} · notes</p>
            <p className="font-bold text-pool-100 break-words">{subject?.label || '…'}</p>
            {subject?.context && <p className="text-xs text-pool-400">{subject.context}</p>}
          </div>
          <button type="button" onClick={onClose} className="desk-btn desk-btn--sm px-3 shrink-0">Close</button>
        </div>

        {list ? (
          <>
            {list.notes.length > 0 && <div>{list.notes.map(n => <NoteItem key={n.id} note={n} onDeleted={() => { load(subject); onChange?.() }} />)}</div>}
            {preview && !list.notes.length && <p className="text-sm text-pool-400">Nothing shared with you on this.</p>}
            {list.alike?.length > 0 && (
              <details className="text-sm">
                <summary className="cursor-pointer font-semibold text-pool-200">{alikeTitle} · {list.alike.length}</summary>
                {list.alike.map(n => (
                  <div key={n.id}>
                    <p className="pt-2 text-xs text-pool-400">{n.context || dayLabel(n.date)}</p>
                    <NoteItem note={n} onDeleted={() => load(subject)} />
                  </div>
                ))}
              </details>
            )}
          </>
        ) : <Loading error={error} />}

        {!preview && setup && (
          <div className="space-y-3 pt-2 border-t border-pool-700">
            <textarea value={text} onChange={e => setText(e.target.value)} maxLength={500} rows={3}
              placeholder="How it went, what you noticed…" aria-label="Note"
              className="w-full bg-pool-800 border border-pool-600 px-3 py-2 text-sm text-pool-100" />
            {trackers.length > 0 ? (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-pool-300">Log a tracker (optional)</p>
                {trackers.map(t => (
                  <div key={t.id} className="space-y-1">
                    <p className="text-xs text-pool-400">{t.name}{t.unit ? ` (${t.unit})` : ''}</p>
                    <ValueInput tracker={t} value={values[t.id]} onChange={v => setValues({ ...values, [t.id]: v })} />
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-pool-400">Want to track something, like times held or effort? <Link to="/me/trackers" className="underline">Make a tracker</Link>.</p>
            )}
            {sharing?.notes.active ? (
              <label className="flex items-center gap-3 text-sm text-pool-200">
                <input type="checkbox" checked={justMe} onChange={e => setJustMe(e.target.checked)} className="w-5 h-5" />
                Just for me: don&apos;t share this one
              </label>
            ) : null}
            <p className="text-xs text-pool-400">
              {sharing?.notes.active
                ? (justMe ? 'Only you will see this note.' : 'Your coach will see this note. They can\'t reply here.')
                : 'Only you can see this. Sharing with your coach is off (Settings).'}
            </p>
            {held && <p className="text-sm text-red-300">Saved, but kept just for you: it reads like a message. Talk to your coach at a session.</p>}
            {error && <p className="text-sm text-red-400">{error}</p>}
            <button type="button" disabled={busy} onClick={save} className="desk-btn desk-btn--primary w-full">Save note</button>
          </div>
        )}
      </div>
    </div>
  )
}

/** A small "Add note" / "Notes · 2" button that opens the sheet for one thing. */
export function NoteButton({ kind, refObj, count = 0, onChange, className = '', label }) {
  const [open, setOpen] = useState(false)
  if (isPreview() && !count) return null
  return (
    <>
      <button type="button" onClick={e => { e.stopPropagation(); setOpen(true) }}
        className={`desk-btn desk-btn--sm px-3 ${className}`}>
        {count ? `Notes · ${count}` : (label || 'Add note')}
      </button>
      {open && <NoteSheet kind={kind} refObj={refObj} onClose={() => setOpen(false)} onChange={onChange} />}
    </>
  )
}

/** Counts of the swimmer's notes by key, for one kind. */
export function useNoteCounts(kind) {
  const [counts, setCounts] = useState({})
  const reload = () => me.notes({ kind, limit: 500 }).then(r => {
    const out = {}
    for (const n of r.notes) out[n.key] = (out[n.key] || 0) + 1
    setCounts(out)
  }).catch(() => {})
  useEffect(() => { reload() }, [kind]) // eslint-disable-line react-hooks/exhaustive-deps
  return [counts, reload]
}

// ---------------------------------------------------------------- all notes

const FILTERS = [['', 'All'], ['line', 'Sets'], ['session', 'Sessions'], ['swim', 'Races'], ['meet', 'Meets'], ['week', 'Weeks'], ['day', 'Days']]

export function SwimmerNotesPage() {
  const [kind, setKind] = useState('')
  const { data, error, reload } = useMine(() => me.notes({ kind }), [kind])
  const preview = isPreview()
  return (
    <>
      <PageHead kicker="Notes" title={preview ? 'Shared with you' : 'My notes'}>
        {preview ? 'Only what they chose to share. Their private notes are not shown.' : 'Everything you\'ve written, newest first.'}
      </PageHead>
      <div className="flex gap-2">
        <Link to="/me/trackers" className="desk-btn flex-1">Trackers</Link>
        {!preview && <Link to="/me/settings" className="desk-btn flex-1">Sharing</Link>}
      </div>
      <Chips label="Show" value={kind} onChange={setKind} options={FILTERS} />
      {!data ? <Loading error={error} /> : (
        <Card>
          {data.notes.length
            ? data.notes.map(n => <NoteItem key={n.id} note={n} showWhat onDeleted={reload} />)
            : <p className="text-sm text-pool-400">No notes yet. Tap a set on a session sheet, a race in Times, or a week in your Plan to add one.</p>}
        </Card>
      )}
    </>
  )
}

// ---------------------------------------------------------------- trackers

function TrackerChart({ tracker }) {
  const points = tracker.values.filter(v => v.number != null).slice(-20)
  if (tracker.kind === 'words' || points.length < 2) return null
  const nums = points.map(p => p.number)
  let lo = Math.min(...nums), hi = Math.max(...nums)
  if (tracker.kind === 'scale') { lo = 1; hi = 10 }
  if (tracker.kind === 'yesno') { lo = 0; hi = 1 }
  if (hi === lo) { hi += 1; lo -= 1 }
  const W = 320, H = 100, x = i => 8 + (i * (W - 16)) / (points.length - 1), y = v => 86 - ((v - lo) / (hi - lo)) * 76
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${tracker.name} over time`}>
      <line x1="0" x2={W} y1="86" y2="86" stroke="rgb(var(--pool-700))" />
      <polyline points={points.map((p, i) => `${x(i)},${y(p.number)}`).join(' ')} fill="none" stroke="rgb(var(--accent-500))" strokeWidth="2" />
      {points.map((p, i) => (
        <rect key={p.id} x={x(i) - 3.5} y={y(p.number) - 3.5} width="7" height="7" fill="rgb(var(--accent-500))">
          <title>{`${p.value} · ${p.label}`}</title>
        </rect>
      ))}
      <text x="8" y={H - 1} fontSize="10" fill="rgb(var(--pool-400))">{dayLabel(points[0].date, { day: 'numeric', month: 'short' })}</text>
      <text x={W - 8} y={H - 1} fontSize="10" textAnchor="end" fill="rgb(var(--pool-400))">{dayLabel(points[points.length - 1].date, { day: 'numeric', month: 'short' })}</text>
    </svg>
  )
}

function TrackerCard({ tracker: t, sharingOn, onChange }) {
  const preview = isPreview()
  const change = async c => { await me.changeTracker(t.id, c).catch(err => alert(err.message)); onChange() }
  const last = t.values[t.values.length - 1]
  return (
    <Card title={t.name} aside={last ? `last: ${last.value}` : 'nothing logged yet'} className={t.archived ? 'opacity-60' : ''}>
      <TrackerChart tracker={t} />
      {t.kind === 'time' && t.values.length > 1 && <p className="text-[11px] text-pool-400">Lower is faster.</p>}
      {t.values.length > 0 && (
        <ul className="text-sm space-y-1">
          {[...t.values].reverse().slice(0, 5).map(v => (
            <li key={v.id} className="flex justify-between gap-3">
              <span className="min-w-0 truncate text-pool-300">{dayLabel(v.date, { day: 'numeric', month: 'short' })} · {v.label}</span>
              <b className="text-pool-100 shrink-0">{v.value}</b>
            </li>
          ))}
        </ul>
      )}
      {!preview && (
        <div className="flex flex-wrap gap-2 pt-1">
          {sharingOn && (
            <button type="button" onClick={() => change({ private: !t.private })} className="desk-btn desk-btn--sm px-3">
              {t.private ? 'Just for me · share it' : 'Shared · make it just for me'}
            </button>
          )}
          <button type="button" onClick={() => change({ archived: !t.archived })} className="desk-btn desk-btn--sm px-3">
            {t.archived ? 'Bring it back' : 'Put away'}
          </button>
        </div>
      )}
    </Card>
  )
}

export function SwimmerTrackersPage() {
  const preview = isPreview()
  const { data, error, reload } = useMine(() => Promise.all([me.trackers(), preview ? null : me.settings()]))
  const [name, setName] = useState('')
  const [kind, setKind] = useState('number')
  const [unit, setUnit] = useState('')
  const [problem, setProblem] = useState('')

  if (!data) return <Loading error={error} />
  const [{ trackers, presets }, settings] = data
  const add = async body => {
    setProblem('')
    try {
      await me.addTracker(body)
      setName('')
      setUnit('')
      reload()
    } catch (err) { setProblem(err.message) }
  }
  const sharingOn = settings?.sharing.trackers.active

  return (
    <>
      <Link to="/me/notes" className="px-1 text-sm font-bold text-accent-400">‹ Notes</Link>
      <PageHead kicker="Trackers" title={preview ? 'Shared trackers' : 'What I track'}>
        {preview ? 'Only values they shared with you.' : 'Log a value with any note: tap a set, a race, a week or a day.'}
      </PageHead>
      {trackers.filter(t => !t.archived).map(t => <TrackerCard key={t.id} tracker={t} sharingOn={sharingOn} onChange={reload} />)}
      {preview && !trackers.length && <Card><p className="text-sm text-pool-400">Nothing shared with you yet.</p></Card>}
      {!preview && (
        <Card title="Track something new">
          {presets.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs text-pool-400">Ready to use:</p>
              {presets.map(p => (
                <button key={p.name} type="button" onClick={() => add({ name: p.name, kind: p.kind, unit: p.unit })}
                  className="desk-btn desk-btn--sm w-full justify-between px-3 text-left">
                  <span>{p.name}</span><span className="text-pool-400 font-normal normal-case tracking-normal">{p.hint}</span>
                </button>
              ))}
            </div>
          )}
          <div className="space-y-2 pt-2">
            <p className="text-xs text-pool-400">Or your own: anything you want to follow.</p>
            <input value={name} onChange={e => setName(e.target.value)} maxLength={60} placeholder="e.g. Underwater kicks off the start"
              aria-label="Tracker name" className="w-full bg-pool-800 border border-pool-600 px-3 py-2 text-sm text-pool-100" />
            <Chips label="Kind" value={kind} onChange={setKind} options={TRACKER_KINDS} />
            {kind === 'number' && (
              <input value={unit} onChange={e => setUnit(e.target.value)} maxLength={20} placeholder="unit (optional), e.g. kicks"
                aria-label="Unit" className="w-full bg-pool-800 border border-pool-600 px-3 py-2 text-sm text-pool-100" />
            )}
            {problem && <p className="text-sm text-red-400">{problem}</p>}
            <button type="button" disabled={!name.trim()} onClick={() => add({ name, kind, unit })} className="desk-btn desk-btn--primary w-full">Add tracker</button>
          </div>
        </Card>
      )}
      {trackers.some(t => t.archived) && (
        <details className="px-1">
          <summary className="cursor-pointer text-sm font-semibold text-pool-300">Put away</summary>
          <div className="space-y-3 pt-2">
            {trackers.filter(t => t.archived).map(t => <TrackerCard key={t.id} tracker={t} sharingOn={sharingOn} onChange={reload} />)}
          </div>
        </details>
      )}
    </>
  )
}

// ---------------------------------------------------------------- settings

function sharingWords(s) {
  if (s.active) return `On. Your coach accepted on ${when(s.coach_at)}.`
  if (s.swimmer_at && s.needs_parent && !s.parent_at) return 'Waiting for a parent to agree.'
  if (s.swimmer_at) return 'You turned it on. Waiting for your coach to accept.'
  return 'Off. Nothing goes to your coach.'
}

const SHARING_HELP = {
  notes: 'Notes you write while this is on, except ones you mark "just for me".',
  trackers: 'Values you log while this is on, for trackers you haven\'t made "just for me".',
  land: 'Land sessions you save while this is on, with their notes, except ones you mark "just for me".',
  land_ai: 'Lets your coach\'s AI staff use the facts of those sessions: exercises, minutes, ratings and soreness. It covers your land goals and the exercises a land coach sets for you too. Never the session\'s name or your notes. They use them to advise your coach, and never contact you. It means sending the facts to an AI company. Turning this off deletes the staff\'s copy straight away, but can\'t take back advice already written from it.',
}

export function SwimmerSettings() {
  const navigate = useNavigate()
  const preview = isPreview()
  const { data, error, setData } = useMine(() => me.settings())
  const [problem, setProblem] = useState('')
  if (!data) return <Loading error={error} />

  const flip = async (kind, on) => {
    const ask = kind === 'land_ai' ? (on
      ? 'Let your coach\'s AI staff use the facts from your land training? It starts once your coach accepts. You can stop it any time.'
      : 'Stop your coach\'s AI staff using your land training? Their copy is deleted now. Your coach can still see what you shared.') : on
      ? `Share ${data.sharing[kind].label.toLowerCase()} with your coach? It starts once your coach accepts. You can stop it any time.`
      : 'Stop sharing? Nothing new goes to your coach. What was already shared stays with them. Starting again needs your coach to accept again.'
    if (!window.confirm(ask)) return
    setProblem('')
    try {
      const { sharing } = await me.setSharing(kind, on)
      setData({ ...data, sharing })
    } catch (err) { setProblem(err.message) }
  }
  const leave = () => { dropDraft(); signOut(); navigate('/me/sign-in', { replace: true }) }
  const needsParent = Object.values(data.sharing).some(s => s.needs_parent)

  return (
    <>
      <PageHead kicker="Settings" title="Settings" />
      <Card title="Sharing with your coach">
        <p className="text-sm text-pool-300">Off unless you turn it on. Your coach has to accept{needsParent ? ', and a parent has to agree' : ''}. Anyone can stop it at any time.</p>
        {Object.entries(data.sharing).map(([kind, s]) => {
          const asked = Boolean(s.swimmer_at)
          const waits = s.needs && !data.sharing[s.needs].swimmer_at      // builds on one that's off
          return (
            <div key={kind} className="pt-3 border-t border-pool-700 space-y-1.5">
              <div className="flex items-center justify-between gap-3">
                <p className="font-bold text-pool-100">{s.label}</p>
                {!preview && !waits && (
                  <button type="button" onClick={() => flip(kind, !asked)} className={`desk-btn desk-btn--sm px-3 ${asked ? '' : 'desk-btn--primary'}`}>
                    {asked ? 'Turn off' : 'Turn on'}
                  </button>
                )}
              </div>
              <p className="text-sm text-pool-200">{waits ? 'Off. Share your land training with your coach first.' : sharingWords(s)}</p>
              <p className="text-xs text-pool-400">{SHARING_HELP[kind]}</p>
            </div>
          )
        })}
        {problem && <p className="text-sm text-red-400">{problem}</p>}
      </Card>
      <LandCoachCard />
      <Card title="Notes, trackers and sharing: the guide">
        <NotesGuideText needsParent={needsParent} />
      </Card>
      <Card title="More">
        <div className="flex flex-col gap-2">
          <Link to="/me/notes" className="desk-btn w-full">My notes</Link>
          <Link to="/me/trackers" className="desk-btn w-full">My trackers</Link>
          <Link to="/me/rules" className="desk-btn w-full">Terms of use</Link>
          {!preview && <button type="button" onClick={leave} className="desk-btn w-full">Sign out</button>}
        </div>
      </Card>
    </>
  )
}
