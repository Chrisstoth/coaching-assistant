// One swimmer, as their land coach sees them: the week to plan around, their land training,
// the season and their goals.
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { land } from '../../landCoachApi'
import GoalProgress, { TargetFields, targetBody } from '../../components/GoalProgress'
import { setWords, setsWords, soreWords, targetWords } from '../../landTraining'
import { dateRange, dayLabel, formatTime, km } from '../../swimmerView'
import { LAND_RATINGS, ratingsText } from '../swimmer/ratings'
import { Card, Loading, PageHead, SubTabs } from '../swimmer/ui'
import useLand from './useLand'

const SHORT = { day: 'numeric', month: 'short' }
const metres = n => `${n.toLocaleString('en-GB')} m`
const join = parts => parts.filter(Boolean).join(' · ')

/** What their swimming coach chose to show, such as an injury. */
export function RightNow({ notes }) {
  return notes.map(n => (
    <p key={n.title} className="px-1 text-sm text-amber-400">
      <b>{n.title}</b>{n.impact ? `: ${n.impact}` : ''}{n.until ? ` (until ${dayLabel(n.until, SHORT)})` : ''}
    </p>
  ))
}

/** Every page needs who it is: the heading and tabs, then the page once they've loaded. */
function WithSwimmer({ children }) {
  const { id } = useParams()
  const { data, error, reload } = useLand(() => land.swimmer(id), [id])
  const base = `/land-coach/s/${id}`
  if (!data) return <><Link to="/land-coach" className="px-1 text-sm font-bold text-accent-400">‹ My swimmers</Link><Loading error={error} /></>
  return (
    <>
      <PageHead kicker={data.squad || 'Swimmer'} title={data.name} />
      <SubTabs tabs={[[base, 'Week', true], [`${base}/land`, 'Land'], [`${base}/season`, 'Season'], [`${base}/goals`, 'Goals']]} />
      <RightNow notes={data.right_now} />
      {children(data, id, reload)}
    </>
  )
}

export const SwimmerWeekPage = () => <WithSwimmer>{(s, id) => <Week swimmer={s} id={id} />}</WithSwimmer>
export const SwimmerLandPage = () => <WithSwimmer>{(s, id, reload) => <Land swimmer={s} id={id} reload={reload} />}</WithSwimmer>
export const SwimmerSeasonPage = () => <WithSwimmer>{(s, id) => <Season id={id} />}</WithSwimmer>
export const SwimmerGoalsPage = () => <WithSwimmer>{(s, id, reload) => <Goals swimmer={s} id={id} reload={reload} />}</WithSwimmer>

// ---------------------------------------------------------------- the week

function Week({ swimmer, id }) {
  const [start, setStart] = useState(null)
  const { data, error } = useLand(() => land.week(id, start), [id, start])
  if (!data) return <Loading error={error} />
  const kinds = Object.fromEntries(swimmer.options.kinds)
  const move = days => {
    const d = new Date(`${data.start}T12:00:00Z`)
    d.setUTCDate(d.getUTCDate() + days)
    setStart(d.toISOString().slice(0, 10))
  }
  return (
    <>
      <div className="flex gap-2">
        <button type="button" disabled={!data.before} onClick={() => move(-7)} className="desk-btn w-14" aria-label="Week before">‹</button>
        <div className="flex flex-1 items-center justify-center text-sm font-bold text-pool-100">{dateRange(data.days[0].date, data.days[6].date)}</div>
        <button type="button" disabled={!data.after} onClick={() => move(7)} className="desk-btn w-14" aria-label="Week after">›</button>
      </div>
      <Card>
        {/* One child, so the days sit together without the card's gaps */}
        <div>{data.days.map(d => <Day key={d.date} day={d} today={data.today} id={id} kinds={kinds} />)}</div>
      </Card>
      <p className="px-1 text-xs text-pool-400">
        A hard swim has 400 m or more of high-intensity work in it. Swims show once their coach has them ready; until then you see the usual time.
      </p>
    </>
  )
}

function Day({ day, today, id, kinds }) {
  const quiet = !day.pool.length && !day.usual.length && !day.land.length && !day.sets.length && !day.galas.length
  return (
    <div className="grid grid-cols-[44px_minmax(0,1fr)_auto] gap-3 border-t border-pool-700 py-2.5 first:border-t-0">
      <div className={day.date === today ? 'text-accent-400' : 'text-pool-300'}>
        <p className="text-xs font-bold uppercase">{dayLabel(day.date, { weekday: 'short' })}</p>
        <p className="text-lg font-extrabold leading-tight">{dayLabel(day.date, { day: 'numeric' })}</p>
      </div>
      <div className="min-w-0 space-y-1.5">
        {day.galas.map(g => <p key={g} className="text-sm font-bold text-orange-400">Gala: {g}</p>)}
        {day.pool.map(p => (
          <Link key={p.id} to={`/land-coach/s/${id}/swim/${p.id}`} className="block text-sm">
            <span className="font-semibold text-pool-100">{p.start_time ? `${p.start_time} ` : ''}{p.title || 'Swim'}</span>
            {p.hard && <span className="font-bold text-red-400"> · hard</span>}
            <span className="block text-xs text-pool-400">
              {join([p.metres && km(p.metres), p.hard_metres > 0 && `${metres(p.hard_metres)} high intensity`,
                p.attended === true ? 'swam it' : p.attended === false && 'missed it',
                p.energy && `energy ${p.energy.energy_before ?? '–'} before, ${p.energy.energy_after ?? '–'} after, out of 5`])}
            </span>
          </Link>
        ))}
        {day.usual.map(u => <p key={u.time} className="text-sm text-pool-400">{u.time} usual swim</p>)}
        {day.land.map(l => (
          <p key={l.id} className="text-sm text-pool-200">
            <b>{l.title || kinds[l.kind]}</b> · {join(['done', l.minutes && `${l.minutes} min`, l.load && `land load ${l.load}`])}
          </p>
        ))}
        {day.sets.map(s => <p key={s.id} className="text-sm text-pool-200"><b>{s.title}</b> · {s.paused ? 'paused by their coach' : 'to do'}</p>)}
        {quiet && <p className="text-sm text-pool-500">Nothing on</p>}
      </div>
      {day.date >= today && (
        <Link to={`/land-coach/s/${id}/set?date=${day.date}`} aria-label={`Set a session for ${dayLabel(day.date)}`} className="px-1 text-xs font-bold text-accent-400">+ Set</Link>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- land training

function Land({ swimmer: s, id, reload }) {
  const [all, setAll] = useState(false)
  const kinds = Object.fromEntries(s.options.kinds), areas = Object.fromEntries(s.options.areas)
  const open = s.sets.filter(x => x.status === 'open'), past = s.sets.filter(x => x.status !== 'open')
  const log = all ? s.log : s.log.slice(0, 6)
  const moving = s.progress.filter(e => e.points.length > 1).slice(0, 8)
  return (
    <>
      <Link to={`/land-coach/s/${id}/set`} className="desk-btn desk-btn--primary w-full">Set a session</Link>
      {open.length > 0 && <Card title="To do">{open.map(x => <SetRow key={x.id} set={x} id={id} kinds={kinds} onChanged={reload} />)}</Card>}
      <Card title="What they've logged" aside={`since ${dayLabel(s.since, SHORT)}`}>
        {log.map(x => (
          <div key={x.id} className="space-y-0.5 border-t border-pool-700 py-2 first:border-t-0">
            <p className="text-sm font-bold text-pool-100">{x.title || kinds[x.kind]}</p>
            <p className="text-xs text-pool-400">{join([dayLabel(x.date), x.minutes && `${x.minutes} min`, x.load != null && `land load ${x.load}`])}</p>
            {x.exercises.map((e, i) => <p key={i} className="text-sm text-pool-300"><b className="text-pool-200">{e.name}</b> {setsWords(e)}</p>)}
            {Object.keys(x.ratings).length > 0 && <p className="text-xs text-pool-300">{ratingsText(x.ratings, LAND_RATINGS)}</p>}
            {x.soreness.length > 0 && <p className="text-xs text-amber-400">Sore: {x.soreness.map(y => soreWords(y, areas)).join(' · ')}</p>}
            {x.notes && <p className="whitespace-pre-line text-sm text-pool-200">{x.notes}</p>}
          </div>
        ))}
        {!s.log.length && <p className="text-sm text-pool-400">Nothing yet. What they log from now on shows here, unless they keep it to themselves.</p>}
        {!all && s.log.length > 6 && <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show earlier ones</button>}
      </Card>
      {moving.length > 0 && (
        <Card title="How it's moving" aside="best set, first to latest">
          {moving.map(e => (
            <div key={`${e.name}-${e.measure}`} className="flex justify-between gap-3 text-sm">
              <span className="min-w-0 text-pool-100">{e.name}</span>
              <span className="text-right text-pool-300">
                {setWords(e.measure, e.points[0].set)} to <b className="text-pool-100">{setWords(e.measure, e.points[e.points.length - 1].set)}</b>
              </span>
            </div>
          ))}
        </Card>
      )}
      <Card title="Pool and land by week">
        <table className="w-full text-right text-xs tabular-nums text-pool-300">
          <thead>
            <tr className="text-pool-400">
              <th scope="col" className="py-1 text-left font-semibold">Week of</th>
              {['Swam', 'High int.', 'Land', 'Land load'].map(h => <th key={h} scope="col" className="pl-2 font-semibold">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {[...s.weeks].reverse().map(w => (
              <tr key={w.week} className="border-t border-pool-700">
                <td className="py-1.5 text-left text-pool-100">{dayLabel(w.week, SHORT)}</td>
                <td className="pl-2">{km(w.metres)}</td>
                <td className="pl-2">{w.hard_metres ? metres(w.hard_metres) : '—'}</td>
                <td className="pl-2">{w.land_sessions || '—'}</td>
                <td className="pl-2">{w.land_load || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-pool-500">Land load is effort out of 5 × minutes. It&apos;s a separate figure from their swimming.</p>
      </Card>
      {past.length > 0 && <Card title="Done or skipped">{past.slice(0, 12).map(x => <SetRow key={x.id} set={x} id={id} kinds={kinds} />)}</Card>}
    </>
  )
}

function SetRow({ set: x, id, kinds, onChanged }) {
  const remove = async () => {
    if (!window.confirm(`Take "${x.title}" off their list?`)) return
    try { await land.deleteSet(x.id); onChanged() } catch (err) { alert(err.message) }
  }
  const state = x.status === 'done' ? `done ${dayLabel(x.done_at, SHORT)}` : x.status === 'skipped' ? 'skipped' : x.paused && 'paused by their coach'
  return (
    <div className="space-y-1 border-t border-pool-700 py-2 first:border-t-0">
      <p className="text-sm font-bold text-pool-100">{x.title}</p>
      <p className="text-xs text-pool-400">
        {join([x.date ? dayLabel(x.date) : 'Any day', x.title !== kinds[x.kind] && kinds[x.kind], x.minutes && `${x.minutes} min`, !x.mine && `from ${x.by}`, state])}
      </p>
      {x.exercises.map((e, i) => {
        const did = x.done?.exercises.find(d => d.name.toLowerCase() === e.name.toLowerCase())
        return (
          <p key={i} className="text-sm text-pool-300">
            <b className="text-pool-200">{e.name}</b> {setsWords(e)}{did && setsWords(did) !== setsWords(e) ? `, did ${setsWords(did)}` : ''}
          </p>
        )
      })}
      {x.note && <p className="text-sm text-pool-200">{x.note}</p>}
      {x.status === 'done' && !x.done && <p className="text-xs text-pool-400">They kept the details to themselves.</p>}
      {x.mine && x.status === 'open' && (
        <div className="flex gap-2">
          <Link to={`/land-coach/s/${id}/set/${x.id}`} className="desk-btn desk-btn--sm px-3">Change</Link>
          <button type="button" onClick={remove} className="desk-btn desk-btn--sm px-3">Take off</button>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- the season

function Season({ id }) {
  const { data, error } = useLand(() => land.plan(id), [id])
  const [all, setAll] = useState(false)
  if (!data) return <Loading error={error} />
  const ahead = data.meets.filter(m => m.when !== 'past')
  const every = data.available ? data.weeks : []
  const weeks = all ? every : every.filter(w => w.i >= (data.this_week ?? 0)).slice(0, 12)
  const top = Math.max(1, ...weeks.map(w => w.load || 0))
  const galasIn = w => data.meets.filter(m => m.date <= w.week_end && (m.date_to || m.date) >= w.week_start)
  return (
    <>
      <Card title="Their galas">
        {ahead.map(m => (
          <div key={m.id} className="flex justify-between gap-3 text-sm">
            <span className="min-w-0 text-pool-100">{m.name}{m.priority && <b className="text-pool-300"> · {m.priority}</b>}</span>
            <span className="shrink-0 text-pool-400">{dateRange(m.date, m.date_to)}</span>
          </div>
        ))}
        {!ahead.length && <p className="text-sm text-pool-400">None down for them yet.</p>}
        {ahead.some(m => m.priority) && <p className="text-xs text-pool-500">A, B or C is how much each one matters to them.</p>}
      </Card>
      <Card title="Swim plan, week by week">
        {!data.available && <p className="text-sm text-pool-400">They&apos;re not on this season&apos;s plan yet.</p>}
        {weeks.map(w => (
          <div key={w.i} className="space-y-1 border-t border-pool-700 py-2 first:border-t-0">
            <div className="flex justify-between gap-3 text-sm">
              <span className="min-w-0">
                <b className="text-pool-100">{dateRange(w.week_start, w.week_end)}</b>
                {w.i === data.this_week && <span className="font-bold text-accent-400"> · this week</span>}
              </span>
              <span className="shrink-0 text-pool-300">{Math.round((w.load || 0) * 100)}%</span>
            </div>
            <div className="h-1.5 bg-pool-700"><div className="h-full bg-accent-500" style={{ width: `${((w.load || 0) / top) * 100}%` }} /></div>
            <p className="text-xs text-pool-400">{join([w.block, w.focus, w.away && 'away', w.camp && 'camp'])}</p>
            {galasIn(w).map(m => <p key={m.id} className="text-xs font-bold text-orange-400">Gala: {m.name}</p>)}
          </div>
        ))}
        {!all && every.length > weeks.length && <button type="button" onClick={() => setAll(true)} className="desk-btn desk-btn--sm w-full">Show the whole season</button>}
        {data.available && <p className="text-xs text-pool-500">The percentage is how hard their coach means the week to feel in the pool. 100% is a full, normal week.</p>}
      </Card>
    </>
  )
}

// ---------------------------------------------------------------- goals

function Goals({ swimmer: s, id, reload }) {
  const [adding, setAdding] = useState(false)
  const landGoals = s.goals.filter(g => g.kind === 'land')
  const others = s.goals.filter(g => g.kind !== 'land' && g.status === 'active')
  const withdraw = async g => {
    if (!window.confirm('Take this suggestion back?')) return
    try { await land.withdrawGoal(id, g.id); reload() } catch (err) { alert(err.message) }
  }
  return (
    <>
      <Card title="Land goals">
        {landGoals.map(g => {
          const waiting = g.status === 'suggested'
          return (
            <div key={g.id} className="space-y-1 border-t border-pool-700 py-2 first:border-t-0">
              <p className="text-sm font-semibold text-pool-100">{g.label}</p>
              <p className="text-xs text-pool-400">
                {join([g.by_when && `by ${g.by_when}`, waiting ? `suggested by ${g.mine ? 'you' : g.suggested_by}, waiting for them` : g.status === 'achieved' && 'achieved'])}
              </p>
              {waiting ? g.target && <p className="text-xs text-pool-300">{targetWords(g.target)}</p> : <GoalProgress goal={g} />}
              {waiting && g.mine && <button type="button" onClick={() => withdraw(g)} className="text-xs text-pool-400 underline">Take it back</button>}
            </div>
          )
        })}
        {!landGoals.length && !adding && <p className="text-sm text-pool-400">None yet.</p>}
        {adding
          ? <Suggest swimmer={s} id={id} onDone={() => { setAdding(false); reload() }} onCancel={() => setAdding(false)} />
          : <button type="button" onClick={() => setAdding(true)} className="desk-btn w-full border-dashed">+ Suggest a goal</button>}
      </Card>
      <Card title="Their other goals">
        {others.map(g => <p key={g.id} className="text-sm text-pool-100">{g.label}{g.by_when && <span className="text-pool-400"> · by {g.by_when}</span>}</p>)}
        {!others.length && <p className="text-sm text-pool-400">None they&apos;ve set.</p>}
      </Card>
      <Card title="Their swimming coach's goals for them">
        {s.coach_goals.map(g => (
          <p key={g.id} className="text-sm text-pool-100">
            {g.label}{g.target_time_seconds ? ` · ${formatTime(g.target_time_seconds)}` : ''}
            <span className="text-pool-400">{g.meet ? ` · by ${g.meet}` : g.deadline ? ` · by ${dayLabel(g.deadline, SHORT)}` : ''}</span>
          </p>
        ))}
        {!s.coach_goals.length && <p className="text-sm text-pool-400">None set.</p>}
      </Card>
    </>
  )
}

function Suggest({ swimmer, id, onDone, onCancel }) {
  const [label, setLabel] = useState('')
  const [byWhen, setByWhen] = useState('')
  const [target, setTarget] = useState(null)
  const [error, setError] = useState('')
  const box = 'w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100'
  const save = async () => {
    setError('')
    try {
      await land.suggestGoal(id, { label, by_when: byWhen || null, target: targetBody(target) })
      onDone()
    } catch (err) { setError(err.message) }
  }
  return (
    <div className="space-y-2">
      <input value={label} onChange={e => setLabel(e.target.value)} maxLength={120} placeholder="e.g. 10 pull-ups in a row" aria-label="Goal" className={box} />
      <input value={byWhen} onChange={e => setByWhen(e.target.value)} maxLength={40} placeholder="By when? (a gala, a month)" aria-label="By when" className={box} />
      <TargetFields value={target} onChange={setTarget} options={swimmer.options} last={swimmer.last_sets} />
      <p className="text-xs text-pool-400">It becomes a goal only if they take it on.</p>
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
      <div className="flex gap-2">
        <button type="button" onClick={onCancel} className="desk-btn flex-1">Cancel</button>
        <button type="button" disabled={!label.trim()} onClick={save} className="desk-btn desk-btn--primary flex-1">Suggest it</button>
      </div>
    </div>
  )
}
