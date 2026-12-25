import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import AttendanceStats from '../../components/AttendanceStats'
import LandStats from '../../components/LandStats'
import UsualSessions from '../../components/UsualSessions'
import WeekKey from '../../components/WeekKey'
import { isPreview, me } from '../../swimmerApi'
import { dayLabel, km } from '../../swimmerView'
import { Card, Loading, RatingSlider, TalkToYourCoach, useMine } from './ui'
import { SESSION_RATINGS, setRatings as onlySet } from './ratings'
import { NoteButton } from './notes'

export default function SwimmerHome() {
  const { data, error, reload } = useMine(() => me.home())
  const { data: attendance } = useMine(() => me.attendance().catch(() => null))
  const { data: land } = useMine(() => me.landOverview().catch(() => null))
  if (!data) return <Loading error={error} />
  const { next_session: next, this_week: week, week_sessions: sessions = [] } = data
  const today = new Date().toLocaleDateString('en-CA')

  return (
    <>
      <header className="px-1">
        <h1 className="text-3xl font-extrabold text-pool-100">Hi {data.first_name}</h1>
        {data.squad && <p className="text-sm text-pool-400">{data.squad}</p>}
      </header>

      <WeekKey week={data.week_key} className="desk-card" />

      <Link to={next ? `/me/training?day=${next.date}` : '/me/training'} className="block">
        <Card title="Next session" aside={next ? (next.ready ? 'Plan ready' : 'Plan not up yet') : null}>
          {next ? (
            <>
              <p className="text-lg font-bold text-pool-100">{dayLabel(next.date)}{next.start_time ? ` · ${next.start_time}` : ''}</p>
              <p className="text-sm text-pool-300">{next.title || 'Session'}{next.my_group ? ` · Group ${next.my_group}` : ''}</p>
              <p className="text-sm font-semibold text-accent-400">{next.ready ? 'See the plan →' : 'Your coach hasn’t put the plan up yet'}</p>
            </>
          ) : <p className="text-sm text-pool-400">Nothing on the timetable in the next two weeks yet.</p>}
        </Card>
      </Link>

      <Card title="This week" aside={week.metres ? `${km(week.metres)} so far` : null}>
        {sessions.length ? (
          <div className="divide-y divide-pool-700">
            {sessions.map(s => <WeekRow key={s.id} s={s} today={today} />)}
          </div>
        ) : <p className="text-sm text-pool-400">No sessions this week.</p>}
      </Card>

      {data.to_assess?.length > 0 && <AssessSession sessions={data.to_assess} onSaved={reload} />}

      <Card title="Attendance">
        {attendance?.overall_total > 0
          ? <AttendanceStats stats={attendance} title={null} bare parts={['summary', 'weekly', 'slots']} />
          : <p className="text-sm text-pool-400">Shows once the register has you on it.</p>}
      </Card>

      {land?.overview && (
        <Card title="Land training" aside={<Link to="/me/training/land" className="underline">See it all</Link>}>
          <LandStats stats={land.overview} parts={['summary', 'weekly']} />
        </Card>
      )}

      <MyUsualSessions />

      <Card title="Notes and trackers">
        <div className="flex gap-2">
          <NoteButton kind="day" refObj={{ date: new Date().toLocaleDateString('en-CA') }} label="Note on today" className="flex-1" />
          <Link to="/me/notes" className="desk-btn desk-btn--sm px-3 flex-1">My notes</Link>
          <Link to="/me/trackers" className="desk-btn desk-btn--sm px-3 flex-1">Trackers</Link>
        </div>
      </Card>

      <TalkToYourCoach />
    </>
  )
}

/** The sessions they usually come to: theirs to set, and the coach's register expects them there. */
function MyUsualSessions() {
  const [slots, setSlots] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { me.slots().then(r => setSlots(r.slots)).catch(() => setSlots([])) }, [])
  if (!slots?.length) return null
  const attending = new Set(slots.filter(s => s.attending).map(s => s.id))
  const toggle = async id => {
    const next = new Set(attending)
    next.has(id) ? next.delete(id) : next.add(id)
    setSaving(true)
    setError('')
    try { setSlots((await me.setSlots([...next])).slots) } catch (e) { setError(e.message) }
    setSaving(false)
  }
  return (
    <>
      <UsualSessions slots={slots} attending={attending} onToggle={toggle} saving={saving} readOnly={isPreview()} />
      {error && <p className="px-1 text-sm text-red-400">{error}</p>}
    </>
  )
}

/** One of this week's sessions: when, what, and where it stands for them. */
function WeekRow({ s, today }) {
  const [text, tone] = s.attended === true ? ['✓ Swum', 'text-emerald-400']
    : s.attended === false ? ['Missed', 'text-pool-400']
      : s.date < today ? ['Not marked yet', 'text-pool-500']
        : s.ready ? ['Plan up', 'text-accent-400'] : ['Plan not up yet', 'text-pool-500']
  return (
    <Link to={`/me/training?day=${s.date}`} className="grid grid-cols-[3.25rem_minmax(0,1fr)_auto] gap-3 items-center py-2">
      <span className="leading-tight">
        <span className="block text-xs font-bold uppercase text-pool-300">{dayLabel(s.date, { weekday: 'short' })}</span>
        <span className="block text-xs text-pool-500 tabular-nums">{s.start_time || ''}</span>
      </span>
      <span className="min-w-0 leading-tight">
        <span className="block text-sm font-semibold text-pool-100 truncate">{s.title || 'Session'}</span>
        <span className="block text-xs text-pool-400">
          {[s.my_group && `Group ${s.my_group}`, s.metres && `${s.metres.toLocaleString('en-GB')} m`].filter(Boolean).join(' · ') || '\u00a0'}
        </span>
      </span>
      <span className={`text-xs font-semibold text-right whitespace-nowrap ${tone}`}>{text}</span>
    </Link>
  )
}

const sessionName = s => `${dayLabel(s.date, { weekday: 'short', day: 'numeric', month: 'short' })}${s.start_time ? ` ${s.start_time}` : ''} · ${s.title || 'Session'}`

/** Rate a session they've swum (attitude, execution, energy before and after,
 * discipline), a few words, and if they like, an update on one of their training goals. */
function AssessSession({ sessions, onSaved }) {
  const preview = isPreview()
  const first = sessions.find(s => !s.assessment && s.attended !== false) || sessions[0]
  const [id, setId] = useState(first.id)
  const session = sessions.find(s => s.id === Number(id)) || first
  const [ratings, setValues] = useState({})
  const [text, setText] = useState('')
  const [justMe, setJustMe] = useState(false)
  const [goals, setGoals] = useState([])
  const [goalId, setGoalId] = useState('')
  const [goalRating, setGoalRating] = useState(null)
  const [goalText, setGoalText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)

  useEffect(() => {
    me.goals().then(r => setGoals(r.own_goals.filter(g => (g.kind || 'training') === 'training' && g.status === 'active'))).catch(() => {})
  }, [])
  // Picking a session they've already assessed brings back what they said
  useEffect(() => {
    setValues(session.assessment?.ratings || {})
    setText(session.assessment?.text || '')
    setJustMe(Boolean(session.assessment?.private))
    setMessage(null)
  }, [session.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const anything = Object.keys(onlySet(ratings)).length > 0 || text.trim()
  const save = async () => {
    setBusy(true)
    setMessage(null)
    try {
      const held = []
      if (anything) {
        const r = await me.addNote({ kind: 'session', ref: { session_id: session.id }, review: true,
          ratings: onlySet(ratings), text: text.trim() || null, private: justMe })
        held.push(...(r.held_because || []))
      }
      if (goalId && goalRating) {
        const r = await me.addUpdate(Number(goalId), { rating: goalRating, text: goalText.trim() || null })
        held.push(...(r.held_because || []))
        setGoalId('')
        setGoalRating(null)
        setGoalText('')
      }
      setMessage(held.length
        ? ['amber', `Saved, but held back because it has ${held.join(', ')}. It stays here and never reaches your coach.`]
        : ['ok', 'Saved.'])
      onSaved?.()
    } catch (err) { setMessage(['red', err.message]) } finally { setBusy(false) }
  }

  return (
    <Card title="Assess a session" aside={session.assessment ? 'Assessed · change it below' : null}>
      <select value={session.id} onChange={e => setId(e.target.value)} aria-label="Which session"
        className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100">
        {sessions.map(s => (
          <option key={s.id} value={s.id}>{sessionName(s)}{s.assessment ? ' ✓' : ''}</option>
        ))}
      </select>
      <div className="space-y-3 pt-1">
        {SESSION_RATINGS.map(([key, label, hint]) => (
          <RatingSlider key={key} label={label} hint={hint} value={ratings[key] ?? null} disabled={preview}
            onChange={v => setValues(r => ({ ...r, [key]: v }))} />
        ))}
      </div>
      <textarea value={text} onChange={e => setText(e.target.value)} maxLength={500} rows={3} aria-label="How it went" disabled={preview}
        placeholder="How it went, what you noticed (optional)"
        className="w-full bg-pool-800 border border-pool-600 rounded-md p-2.5 text-sm text-pool-100 resize-none" />
      <label className="flex items-center gap-2 text-sm text-pool-300">
        <input type="checkbox" checked={justMe} onChange={e => setJustMe(e.target.checked)} disabled={preview} className="w-4 h-4" />
        Just for me
      </label>

      {goals.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-pool-700">
          <select value={goalId} onChange={e => setGoalId(e.target.value)} aria-label="Update a training goal" disabled={preview}
            className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100">
            <option value="">Update a training goal too? (optional)</option>
            {goals.map(g => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          {goalId && (
            <>
              <div role="group" aria-label="How's the goal going, 1 to 5" className="flex gap-1.5">
                {[1, 2, 3, 4, 5].map(n => (
                  <button key={n} type="button" onClick={() => setGoalRating(n)} aria-pressed={goalRating === n}
                    className={`desk-btn desk-btn--sm flex-1 text-base ${goalRating === n ? 'desk-btn--primary' : ''}`}>{n}</button>
                ))}
              </div>
              <input value={goalText} onChange={e => setGoalText(e.target.value)} maxLength={280} aria-label="Goal update"
                placeholder="A few words on the goal (optional)"
                className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100" />
            </>
          )}
        </div>
      )}

      {!preview && (
        <button type="button" onClick={save} disabled={busy || (!anything && !(goalId && goalRating))} className="desk-btn desk-btn--primary w-full">
          {busy ? 'Saving…' : session.assessment ? 'Save changes' : 'Save'}
        </button>
      )}
      {message && <p className={`text-sm ${message[0] === 'ok' ? 'text-emerald-400' : message[0] === 'red' ? 'text-red-400' : 'text-amber-400'}`}>{message[1]}</p>}
    </Card>
  )
}

