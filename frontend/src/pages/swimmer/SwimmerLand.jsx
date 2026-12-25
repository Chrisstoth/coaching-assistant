// The swimmer's own land training log (docs/design/swimmer-view.md, Land training).
// It's theirs: a session goes to the coach only while sharing is on (Settings), and never
// when it's marked "just for me". Logging one is in LandForm.jsx.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { getInvite, me } from '../../swimmerApi'
import { dayLabel } from '../../swimmerView'
import { galaWords, readDraft, setWords, setsWords, soreWords, weekWords } from '../../landTraining'
import LandStats from '../../components/LandStats'
import { LAND_RATINGS, ratingsText } from './ratings'
import { Card, Loading, useMine } from './ui'

const SHORT = { day: 'numeric', month: 'short' }
const HOME = '/me/training/land'

function Private() {
  return (
    <Card title="Land training">
      <p className="text-sm text-pool-200">A preview doesn&apos;t show land training. Anything they&apos;ve shared with you is on their page, under Training.</p>
    </Card>
  )
}

const Back = () => <Link to={HOME} className="px-1 text-sm font-bold text-accent-400">‹ Land training</Link>

// ---------------------------------------------------------------- the log

export function LandLog() {
  const { data, error, reload } = useMine(() => me.land())
  const [all, setAll] = useState(false)
  if (!data) return <Loading error={error} />
  if (data.hidden) return <Private />
  const draft = readDraft(getInvite())
  const shown = all ? data.sessions : data.sessions.slice(0, 5)
  return (
    <>
      <div className="flex gap-2">
        <Link to={`${HOME}/new`} className="desk-btn desk-btn--primary flex-1">{draft ? 'Carry on logging' : 'Log a session'}</Link>
        <Link to={`${HOME}/progress`} className="desk-btn flex-1">Progress</Link>
      </div>
      <p className="px-1 text-xs text-pool-400">
        {data.sharing.land || data.land_coaches.length
          ? `What you log goes to ${[data.sharing.land && 'your coach', ...data.land_coaches].filter(Boolean).join(' and ')}, unless you mark it "just for me".`
          : 'Only you can see what you log.'}{' '}
        <Link to="/me/settings" className="underline">Sharing</Link>
      </p>
      {data.sets.length > 0 && <SetForYou sets={data.sets} options={data.options} onChanged={reload} />}
      {data.overview && <Card title="How it’s going"><LandStats stats={data.overview} parts={['summary', 'kinds']} /></Card>}
      {data.sessions.length > 0 && <WeeksCard weeks={data.weeks} gala={data.next_gala} />}
      {data.sessions.length
        ? (
          <Card title="Sessions">
            {shown.map(s => <SessionRow key={s.id} s={s} options={data.options} onChanged={reload} />)}
            {!all && data.sessions.length > 5 && (
              <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show earlier ones</button>
            )}
            {all && data.total > data.sessions.length && <p className="text-xs text-pool-400">Your last {data.sessions.length} of {data.total}.</p>}
          </Card>
        ) : (
          <Card title="Nothing logged yet">
            <p className="text-sm text-pool-300">Gym, circuits, stretching, a run: anything you do out of the pool. Add as much or as little as you like.</p>
          </Card>
        )}
      {data.routines.length > 0 && <Routines routines={data.routines} onChanged={reload} />}
    </>
  )
}

/** What their land coach set, soonest first. Nothing to reply to: do it, change it as you log it, or skip it. */
function SetForYou({ sets, options, onChanged }) {
  const navigate = useNavigate()
  const kinds = Object.fromEntries(options.kinds)
  const today = new Date().toLocaleDateString('en-CA')
  const [all, setAll] = useState(false)
  const start = s => {
    const draft = readDraft(getInvite())
    if (draft && draft.set_id !== s.id && !window.confirm('You have a session half filled in. Start this one instead?')) return
    navigate(`${HOME}/new?set=${s.id}`)
  }
  const skip = async s => {
    if (!window.confirm(`Skip "${s.title}"? ${s.by} will see that you skipped it.`)) return
    try { await me.skipLandSet(s.id); onChanged() } catch (err) { alert(err.message) }
  }
  return (
    <Card title="Set for you">
      {(all ? sets : sets.slice(0, 3)).map(s => (
        <div key={s.id} className="space-y-1.5 border-t border-pool-700 py-2 first:border-t-0">
          <p className="font-bold text-pool-100">{s.title}</p>
          <p className="text-xs text-pool-400">
            {[!s.date ? 'Any day' : s.date === today ? 'Today' : s.date < today ? `Was for ${dayLabel(s.date)}` : dayLabel(s.date),
              s.title !== kinds[s.kind] && kinds[s.kind], s.minutes && `${s.minutes} min`, `from ${s.by}`].filter(Boolean).join(' · ')}
          </p>
          {s.exercises.map((e, i) => <p key={i} className="text-sm text-pool-300"><b className="text-pool-100">{e.name}</b> {setsWords(e)}</p>)}
          {s.note && <p className="text-sm text-pool-200">{s.note}</p>}
          <div className="flex gap-2">
            <button type="button" onClick={() => start(s)} className="desk-btn desk-btn--sm desk-btn--primary flex-1">Log it</button>
            <button type="button" onClick={() => skip(s)} className="desk-btn desk-btn--sm px-4">Skip</button>
          </div>
        </div>
      ))}
      {!all && sets.length > 3 && <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show all {sets.length}</button>}
      <p className="text-xs text-pool-500">Sore, ill or not sure about it? Leave it, and talk to them or your coach at a session.</p>
    </Card>
  )
}

/** Land load a week, for ten weeks. Tap a bar for that week. */
function WeeksCard({ weeks, gala }) {
  const [picked, setPicked] = useState(weeks.length - 1)
  const most = Math.max(...weeks.map(w => w.load))
  const week = weeks[picked]
  const compare = weekWords(weeks)
  const W = 320, BASE = 96, slot = W / weeks.length
  const name = i => (i === weeks.length - 1 ? 'This week' : `Week of ${dayLabel(weeks[i].week, SHORT)}`)
  return (
    <Card title="Land load by week">
      {most > 0 ? (
        <svg viewBox={`0 0 ${W} 114`} className="w-full" role="group" aria-label="Land load by week">
          <line x1="0" x2={W} y1={BASE} y2={BASE} stroke="rgb(var(--pool-600))" />
          {weeks.map((w, i) => {
            const h = w.load ? Math.max(4, (w.load / most) * 80) : 0
            const x = i * slot + (slot - 18) / 2
            return (
              <g key={w.week} role="button" tabIndex={0} aria-label={`${name(i)}: load ${w.load}`} aria-pressed={i === picked}
                onClick={() => setPicked(i)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setPicked(i) } }}
                className="cursor-pointer">
                <title>{`${name(i)}: load ${w.load}`}</title>
                <rect x={i * slot} y="0" width={slot} height="114" fill="transparent" />
                {h > 0 && (
                  <path d={`M${x} ${BASE} V${BASE - h + 4} q0 -4 4 -4 h10 q4 0 4 4 V${BASE} z`}
                    fill="rgb(var(--accent-500))" opacity={i === picked ? 1 : 0.45} />
                )}
                {(i === picked || i === 0) && (
                  <text x={Math.min(Math.max(i * slot + slot / 2, 18), W - 18)} y="110" fontSize="10" textAnchor="middle"
                    fill={`rgb(var(--${i === picked ? 'pool-100' : 'pool-400'}))`}>{dayLabel(w.week, SHORT)}</text>
                )}
              </g>
            )
          })}
        </svg>
      ) : <p className="text-sm text-pool-400">Give a session its minutes and an effort rating and its load shows here.</p>}
      <p className="text-sm text-pool-200">
        <b className="text-pool-100">{name(picked)}</b> · {week.sessions} session{week.sessions === 1 ? '' : 's'} · {week.minutes} min · load {week.load}
      </p>
      {week.unrated > 0 && <p className="text-xs text-pool-400">{week.unrated} without minutes or an effort rating, so not in the load.</p>}
      {(compare || gala) && <p className="text-sm text-pool-300">{[compare?.text, galaWords(gala)].filter(Boolean).join(' ')}</p>}
      <p className="text-xs text-pool-500">Load is effort × minutes. It&apos;s separate from your swim load.</p>
    </Card>
  )
}

function SharedBadge({ s }) {
  const [text, tone] = s.held ? ['Kept just for you: it reads like a message', 'text-red-300']
    : s.shared === 'now' ? ['Shared with your coach', 'text-accent-400']
      : s.shared === 'earlier' ? ['Your coach has an earlier version', 'text-pool-400'] : ['Only you', 'text-pool-400']
  const others = s.seen_by?.length ? `${s.seen_by.join(' and ')} can see it` : ''
  return <p className={`text-[11px] font-semibold ${others ? 'text-accent-400' : tone}`}>{others && !s.shared ? others : [text, others].filter(Boolean).join(' · ')}</p>
}

function SessionRow({ s, options, onChanged }) {
  const [open, setOpen] = useState(false)
  const [saved, setSaved] = useState('')
  const kinds = Object.fromEntries(options.kinds), areas = Object.fromEntries(options.areas)
  const parts = Object.fromEntries(options.parts), setBy = Object.fromEntries(options.set_by)
  const remove = async () => {
    if (!window.confirm(s.shared ? 'Delete this session? Your coach keeps what was already shared with them.' : 'Delete this session? It can\'t be brought back.')) return
    try { await me.deleteLand(s.id); onChanged() } catch (err) { alert(err.message) }
  }
  const routine = async () => {
    const name = window.prompt('Name this routine. Using the name of one you have replaces it.', s.title || kinds[s.kind])
    if (!name?.trim()) return
    try { await me.saveLandRoutine(name, s.id); setSaved('Saved as a routine.'); onChanged() } catch (err) { setSaved(err.message) }
  }
  const swim = s.next_swim
  return (
    <div className="py-2 border-t border-pool-700 first:border-t-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-start justify-between gap-3 text-left">
        <span className="min-w-0">
          <span className="block font-bold text-pool-100">{s.title || kinds[s.kind]}</span>
          <span className="block text-xs text-pool-400">
            {[dayLabel(s.date), parts[s.part], s.title && kinds[s.kind], s.minutes && `${s.minutes} min`].filter(Boolean).join(' · ')}
          </span>
        </span>
        <span className="shrink-0 text-right text-xs text-pool-400">
          {s.load != null && <span className="block font-semibold text-pool-200">Load {s.load}</span>}
          <span className="text-accent-400 font-bold">{open ? 'Close' : 'Open'}</span>
        </span>
      </button>
      {open && (
        <div className="space-y-2 pt-1">
          {s.exercises.map((e, i) => (
            <div key={i} className="text-sm">
              <p className="font-semibold text-pool-100">{e.name}</p>
              <p className="text-pool-300">{setsWords(e)}</p>
            </div>
          ))}
          {Object.keys(s.ratings).length > 0 && <p className="text-xs text-pool-200">{ratingsText(s.ratings, LAND_RATINGS)}</p>}
          {s.soreness.length > 0 && <p className="text-xs text-pool-200">Sore: {s.soreness.map(x => soreWords(x, areas)).join(' · ')}</p>}
          {s.set_by && <p className="text-xs text-pool-400">Set by: {setBy[s.set_by]}</p>}
          {s.notes && <p className="text-sm text-pool-100 whitespace-pre-line">{s.notes}</p>}
          {swim && (
            <p className="text-xs text-pool-400">
              Next swim: {dayLabel(swim.date, { weekday: 'short' })} {swim.start_time || ''}
              {swim.energy_before ? `, energy before it ${swim.energy_before.toFixed(1)}/5` : '. Rate it on Home to see your energy going in.'}
            </p>
          )}
          <SharedBadge s={s} />
          <div className="flex flex-wrap gap-2 pt-1">
            <Link to={`${HOME}/${s.id}`} className="desk-btn desk-btn--sm px-3">Change</Link>
            {s.exercises.length > 0 && <button type="button" onClick={routine} className="desk-btn desk-btn--sm px-3">Save as routine</button>}
            <button type="button" onClick={remove} className="desk-btn desk-btn--sm px-3">Delete</button>
          </div>
          {saved && <p className="text-xs text-pool-300" role="status">{saved}</p>}
        </div>
      )}
    </div>
  )
}

function Routines({ routines, onChanged }) {
  const remove = async r => {
    if (!window.confirm(`Delete the routine "${r.name}"? Sessions you logged with it stay.`)) return
    try { await me.deleteLandRoutine(r.id); onChanged() } catch (err) { alert(err.message) }
  }
  return (
    <Card title="My routines">
      {routines.map(r => (
        <div key={r.id} className="flex items-center justify-between gap-3 py-1.5 border-t border-pool-700 first:border-t-0">
          <span className="min-w-0">
            <span className="block text-sm font-semibold text-pool-100">{r.name}</span>
            <span className="block text-xs text-pool-400 truncate">{r.exercises.map(e => e.name).join(', ')}</span>
          </span>
          <button type="button" onClick={() => remove(r)} className="shrink-0 text-xs text-pool-400 underline">Delete</button>
        </div>
      ))}
    </Card>
  )
}

// ---------------------------------------------------------------- progress

export function LandProgress() {
  const { data, error } = useMine(() => me.landProgress())
  if (!data) return <Loading error={error} />
  if (data.hidden) return <Private />
  return (
    <>
      <Back />
      <p className="px-1 text-sm text-pool-400">Your best set each time you did it.</p>
      {data.exercises.length
        ? data.exercises.map(e => <ExerciseProgress key={`${e.name}-${e.measure}`} exercise={e} />)
        : <Card><p className="text-sm text-pool-400">Log a session with exercises in it and they show here.</p></Card>}
    </>
  )
}

function ExerciseProgress({ exercise: e }) {
  const points = e.points.slice(-20)
  const [picked, setPicked] = useState(points.length - 1)
  const last = points[points.length - 1], shown = points[picked]
  const values = points.map(p => p.value)
  let lo = Math.min(...values), hi = Math.max(...values)
  const flat = lo === hi
  if (flat) { lo -= 1; hi += 1 }
  const W = 320, x = i => 10 + (i * (W - 20)) / (points.length - 1), y = v => 78 - ((v - lo) / (hi - lo)) * 60
  return (
    <Card title={e.name} aside={`last: ${setWords(e.measure, last.set)}`}>
      {points.length > 1 ? (
        <>
          <svg viewBox={`0 0 ${W} 104`} className="w-full" role="group" aria-label={`${e.name} over time`}>
            <line x1="0" x2={W} y1="88" y2="88" stroke="rgb(var(--pool-600))" />
            <polyline points={points.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')} fill="none" stroke="rgb(var(--accent-500))" strokeWidth="2" strokeLinejoin="round" />
            {points.map((p, i) => (
              <g key={i} role="button" tabIndex={0} aria-pressed={i === picked} aria-label={`${dayLabel(p.date, SHORT)}: ${setWords(e.measure, p.set)}`}
                onClick={() => setPicked(i)} onKeyDown={ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); setPicked(i) } }} className="cursor-pointer">
                <title>{`${dayLabel(p.date, SHORT)}: ${setWords(e.measure, p.set)}`}</title>
                <rect x={x(i) - (W - 20) / (points.length - 1) / 2} y="0" width={(W - 20) / (points.length - 1)} height="104" fill="transparent" />
                <circle cx={x(i)} cy={y(p.value)} r={i === picked ? 6 : 4} fill="rgb(var(--accent-500))" stroke="var(--desk-bg)" strokeWidth="2" />
              </g>
            ))}
            <text x="4" y="101" fontSize="10" fill="rgb(var(--pool-400))">{dayLabel(points[0].date, SHORT)}</text>
            <text x={W - 4} y="101" fontSize="10" textAnchor="end" fill="rgb(var(--pool-400))">{dayLabel(last.date, SHORT)}</text>
          </svg>
          <p className="text-sm text-pool-200"><b className="text-pool-100">{setWords(e.measure, shown.set)}</b> · {dayLabel(shown.date, SHORT)}</p>
        </>
      ) : <p className="text-sm text-pool-400">Once so far, on {dayLabel(last.date, SHORT)}. A chart starts from the second time.</p>}
    </Card>
  )
}
