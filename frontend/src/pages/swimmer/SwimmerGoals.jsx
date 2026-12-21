import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { me } from '../../swimmerApi'
import { dayLabel, formatTime, weeklyRatings } from '../../swimmerView'
import { Card, Loading, PageHead, useMine } from './ui'

const HELD = 'Held back: it reads like a message (contact details, a link or "message me"). It stays here and never reaches your coach.'

function heldText(reasons) {
  return reasons?.length ? `Held back because it has ${reasons.join(', ')}. It stays here and never reaches your coach.` : ''
}

export function SwimmerGoals() {
  const { data, error, reload } = useMine(() => me.goals())
  const [adding, setAdding] = useState(false)
  if (!data) return <Loading error={error} />
  const active = data.own_goals.filter(g => g.status === 'active')
  const closed = data.own_goals.filter(g => g.status !== 'active')

  return (
    <>
      <div className="flex items-end justify-between px-1">
        <PageHead kicker="Goals" title="Two lists, two owners" />
        <Link to="/me/goals/guide" className="text-sm font-bold text-accent-400 pb-1">Goals guide →</Link>
      </div>

      <Card title="From your coach" aside="Read only">
        {data.coach_goals.length ? data.coach_goals.map(g => (
          <div key={g.id} className="flex justify-between gap-3 text-sm py-1">
            <span className={g.achieved ? 'text-pool-400 line-through' : 'text-pool-100'}>
              {g.label}{g.target_time_seconds ? ` · ${formatTime(g.target_time_seconds)}` : ''}
            </span>
            <span className="text-pool-400 text-right">{g.achieved ? 'done' : g.meet ? `by ${g.meet}` : g.deadline ? `by ${dayLabel(g.deadline, { day: 'numeric', month: 'short' })}` : ''}</span>
          </div>
        )) : <p className="text-sm text-pool-400">None set yet.</p>}
      </Card>

      <Card title="Mine" aside="Coach can read, not change">
        {active.map(g => <GoalRow key={g.id} goal={g} />)}
        {!active.length && !adding && <p className="text-sm text-pool-400">No goals of your own yet.</p>}
        {adding
          ? <NewGoal onDone={() => { setAdding(false); reload() }} />
          : <button type="button" onClick={() => setAdding(true)} className="desk-btn w-full border-dashed">+ Add a goal of my own</button>}
      </Card>

      {closed.length > 0 && (
        <Card title="Finished with">
          {closed.map(g => <GoalRow key={g.id} goal={g} />)}
        </Card>
      )}

      <Card tone="now" title="Want to talk about a goal?">
        <p className="text-sm text-pool-300">Bring it up with your coach at a session. Goals and updates can&apos;t carry messages.</p>
      </Card>
    </>
  )
}

function GoalRow({ goal }) {
  const latest = goal.updates[0]
  return (
    <Link to={`/me/goals/${goal.id}`} className="block py-2 border-b border-pool-700 last:border-0">
      <div className="flex justify-between gap-3 text-sm">
        <span className="font-semibold text-pool-100">{goal.label}</span>
        <span className="text-pool-400 text-right">{goal.status === 'achieved' ? 'achieved' : goal.status === 'dropped' ? 'dropped' : goal.by_when || ''}</span>
      </div>
      <p className="text-xs text-pool-400">
        {goal.held ? 'Held back · only you can see it · ' : ''}
        {latest ? `Last rated ${latest.rating}/5 · ${goal.updates.length} update${goal.updates.length === 1 ? '' : 's'}` : 'No updates yet'}
        <span className="text-accent-400 font-bold"> · open →</span>
      </p>
    </Link>
  )
}

function NewGoal({ onDone }) {
  const [label, setLabel] = useState('')
  const [byWhen, setByWhen] = useState('')
  const [error, setError] = useState('')
  const [held, setHeld] = useState('')
  const save = async () => {
    setError('')
    try {
      const r = await me.addGoal({ label, by_when: byWhen || null })
      if (r.held_because?.length) setHeld(heldText(r.held_because))
      else onDone()
    } catch (err) { setError(err.message) }
  }
  if (held) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-amber-400">{held}</p>
        <button type="button" onClick={onDone} className="desk-btn w-full">OK</button>
      </div>
    )
  }
  return (
    <div className="space-y-2 pt-1">
      <input value={label} onChange={e => setLabel(e.target.value)} maxLength={120} placeholder="e.g. 5 kicks off every wall in main sets"
        className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100" aria-label="Goal" />
      <input value={byWhen} onChange={e => setByWhen(e.target.value)} maxLength={40} placeholder="By when? (a meet, a month)"
        className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100" aria-label="By when" />
      <p className="text-xs text-pool-400">Make it SMART: <Link to="/me/goals/guide" className="underline">see the goals guide</Link>.</p>
      {error && <p className="text-sm text-red-400">{error}</p>}
      <div className="flex gap-2">
        <button type="button" onClick={onDone} className="desk-btn flex-1">Cancel</button>
        <button type="button" disabled={!label.trim()} onClick={save} className="desk-btn desk-btn--primary flex-1">Save goal</button>
      </div>
    </div>
  )
}

export function GoalDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, error, reload } = useMine(() => me.goals(), [id])
  const [rating, setRating] = useState(3)
  const [text, setText] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  if (!data) return <Loading error={error} />
  const goal = data.own_goals.find(g => String(g.id) === id)
  if (!goal) return <Loading error="That goal isn't here." />

  const save = async () => {
    setBusy(true)
    setNote('')
    try {
      const r = await me.addUpdate(goal.id, { rating, text: text.trim() || null })
      setNote(r.held_because?.length ? heldText(r.held_because) : 'Saved.')
      setText('')
      await reload()
    } catch (err) { setNote(err.message) } finally { setBusy(false) }
  }
  const setStatus = status => me.setGoalStatus(goal.id, status).then(() => (status === 'active' ? reload() : navigate('/me/goals')))

  return (
    <>
      <Link to="/me/goals" className="px-1 text-sm font-bold text-accent-400">‹ Goals</Link>
      <PageHead kicker="Goal updates · my goal" title={goal.label}>
        {[goal.by_when && `by ${goal.by_when}`, goal.created_at && `set ${dayLabel(goal.created_at, { day: 'numeric', month: 'short' })}`].filter(Boolean).join(' · ')}
      </PageHead>
      {goal.held && <p className="px-1 text-sm text-amber-400">{HELD}</p>}

      <Card title="How it's going · weekly" aside="1 = not yet · 5 = nailed it">
        <RatingChart updates={goal.updates} />
      </Card>

      {goal.status === 'active' && (
        <Card title="Add an update">
          <textarea value={text} onChange={e => setText(e.target.value)} maxLength={280} rows={3} aria-label="Update"
            placeholder="What happened, what you noticed, what you'll try next"
            className="w-full bg-pool-800 border border-pool-600 rounded-md p-3 text-sm text-pool-100 resize-none" />
          <div role="group" aria-label="How's it going, 1 to 5" className="flex gap-1.5">
            {[1, 2, 3, 4, 5].map(n => (
              <button key={n} type="button" onClick={() => setRating(n)} aria-pressed={rating === n}
                className={`desk-btn flex-1 text-base ${rating === n ? 'desk-btn--primary' : ''}`}>{n}</button>
            ))}
          </div>
          <button type="button" disabled={busy} onClick={save} className="desk-btn desk-btn--primary w-full">Save update</button>
          {note && <p className={`text-sm ${note === 'Saved.' ? 'text-emerald-400' : 'text-amber-400'}`}>{note}</p>}
          <p className="text-xs text-pool-400">Your coach can read your updates but can&apos;t reply or change them. Questions go to your coach at a session.</p>
        </Card>
      )}

      <Card title="My updates">
        {goal.updates.length ? goal.updates.map(u => (
          <div key={u.id} className="grid grid-cols-[32px_minmax(0,1fr)] gap-3 py-1.5 text-sm">
            <span className="h-8 flex items-center justify-center font-extrabold bg-pool-700 text-pool-100">{u.rating}</span>
            <span className="text-pool-200">
              <b>{dayLabel(u.created_at, { day: 'numeric', month: 'short' })}</b>{u.text ? ` · ${u.text}` : ' · rating only'}
              {u.held && <span className="block text-xs text-amber-400">Held back: only you can see this one.</span>}
            </span>
          </div>
        )) : <p className="text-sm text-pool-400">No updates yet.</p>}
      </Card>

      <div className="flex gap-2">
        {goal.status === 'active' ? (
          <>
            <button type="button" onClick={() => setStatus('achieved')} className="desk-btn desk-btn--primary flex-1">Done it</button>
            <button type="button" onClick={() => setStatus('dropped')} className="desk-btn flex-1">Drop this goal</button>
          </>
        ) : <button type="button" onClick={() => setStatus('active')} className="desk-btn flex-1">Bring it back</button>}
      </div>
    </>
  )
}

function RatingChart({ updates }) {
  const points = weeklyRatings(updates).slice(-12)
  if (!points.length) return <p className="text-sm text-pool-400">Rate it once and your weeks start to show here.</p>
  const W = 320, H = 110, x = i => 24 + (points.length === 1 ? 0 : (i * (W - 40)) / (points.length - 1)), y = r => 94 - (r - 1) * 20
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Weekly self-ratings">
      {[1, 3, 5].map(r => (
        <g key={r}>
          <line x1="22" x2={W} y1={y(r)} y2={y(r)} stroke="rgb(var(--pool-700))" />
          <text x="10" y={y(r) + 4} fontSize="10" textAnchor="middle" fill="rgb(var(--pool-400))">{r}</text>
        </g>
      ))}
      <polyline points={points.map((p, i) => `${x(i)},${y(p.rating)}`).join(' ')} fill="none" stroke="rgb(var(--accent-500))" strokeWidth="2" />
      {points.map((p, i) => (
        <rect key={p.week} x={x(i) - 4} y={y(p.rating) - 4} width="8" height="8" strokeWidth="2"
          stroke="rgb(var(--accent-500))" fill={p.wrote ? 'rgb(var(--accent-500))' : 'rgb(var(--pool-900))'} />
      ))}
      <text x="24" y={H - 2} fontSize="10" fill="rgb(var(--pool-400))">{dayLabel(points[0].week, { day: 'numeric', month: 'short' })}</text>
      <text x={W} y={H - 2} fontSize="10" textAnchor="end" fill="rgb(var(--pool-400))">this week</text>
    </svg>
  )
}

const SMART = [
  ['S', 'Specific', 'One event or skill, not "get faster".'],
  ['M', 'Measurable', 'A time, a count or a 1–5 rating you can check.'],
  ['A', 'Achievable', 'A stretch, but in reach from where you are now.'],
  ['R', 'Relevant', 'It helps your main event or this part of the season.'],
  ['T', 'Time-bound', 'By a meet, a month or a date.'],
]

export function GoalsGuide() {
  const [smart, setSmart] = useState(true)
  return (
    <>
      <Link to="/me/goals" className="px-1 text-sm font-bold text-accent-400">‹ Goals</Link>
      <PageHead kicker="Goals guide" title="Make it SMART" />
      <Card>
        {SMART.map(([k, word, ask]) => (
          <div key={k} className="grid grid-cols-[36px_minmax(0,1fr)] gap-3 py-1.5 items-center">
            <span className="h-9 flex items-center justify-center text-lg font-extrabold bg-pool-100 text-pool-900">{k}</span>
            <span className="text-sm"><b className="text-pool-100">{word}</b><span className="block text-pool-300">{ask}</span></span>
          </div>
        ))}
      </Card>
      <Card>
        <div className="flex gap-1.5">
          <button type="button" onClick={() => setSmart(false)} aria-pressed={!smart} className={`desk-btn flex-1 ${!smart ? 'desk-btn--primary' : ''}`}>Vague</button>
          <button type="button" onClick={() => setSmart(true)} aria-pressed={smart} className={`desk-btn flex-1 ${smart ? 'desk-btn--primary' : ''}`}>SMART</button>
        </div>
        <p className="text-base font-bold text-pool-100">
          {smart ? '100 Free under 58.5 SC by the Winter Open, with 5 kicks off every wall.' : 'Get faster at freestyle.'}
        </p>
        <p className="text-sm text-pool-400">
          {smart
            ? 'One event, a time you can check, a small step from your PB, your main event, and a date. The walls part is a process goal that gets you there.'
            : "Which distance? Faster than what, and by when? You'd never know whether you'd done it."}
        </p>
      </Card>
      <Card title="Mix three kinds">
        <p className="text-sm text-pool-200"><b>Process</b> · what you do every session: &quot;5 kicks off every wall.&quot; Fully in your control.</p>
        <p className="text-sm text-pool-200"><b>Performance</b> · a time or a set: &quot;100 Free under 58.5.&quot; Mostly yours.</p>
        <p className="text-sm text-pool-200"><b>Outcome</b> · a place or a final: &quot;Make the regional final.&quot; Depends on others too.</p>
      </Card>
      <Card tone="now">
        <p className="text-sm text-pool-300"><b className="text-pool-100">Not sure it&apos;s realistic?</b> Talk it through with your coach at a session.</p>
      </Card>
    </>
  )
}
