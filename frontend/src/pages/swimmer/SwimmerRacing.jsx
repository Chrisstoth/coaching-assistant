import { Link } from 'react-router-dom'
import MeetCalendar, { meetDates } from '../../components/MeetCalendar'
import { isPreview, me } from '../../swimmerApi'
import { dateRange, formatTime } from '../../swimmerView'
import { CoachGoals, GoalsBoard } from './SwimmerGoals'
import { NoteButton, useNoteCounts } from './notes'
import { Card, Loading, PageHead, useMine } from './ui'

/** Racing: the galas they're aiming at, their racing goals (and the coach's), the
 * calendar of galas coming up as the coach sees it, and their last meet. */
export default function SwimmerRacing() {
  const { data: goals, error, reload } = useMine(() => me.goals())
  const { data: cal, reload: reloadCal } = useMine(() => me.meets())
  const { data: home } = useMine(() => me.home())
  const targets = (goals?.own_goals || []).filter(g => g.kind === 'meet' && g.status === 'active')
  const picked = new Set(targets.map(g => g.meet_id))
  const meetsById = Object.fromEntries((cal?.meets || []).map(m => [m.id, m]))

  const aim = async m => {
    if (isPreview()) return
    const existing = targets.find(g => g.meet_id === m.id)
    if (existing) await me.setGoalStatus(existing.id, 'dropped')
    else await me.addGoal({ kind: 'meet', meet_id: m.id })
    reload()
    reloadCal()
  }

  if (!goals) return <Loading error={error} />
  return (
    <>
      <PageHead kicker="Racing" title="Racing" />

      <Card title="Galas I'm aiming at">
        {targets.length ? targets.map(g => {
          const m = meetsById[g.meet_id]
          return (
            <Link key={g.id} to={`/me/goals/${g.id}`} className="flex items-center justify-between gap-3 py-1.5">
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-pool-100 truncate">{g.label}</span>
                <span className="block text-xs text-pool-400">
                  {m ? `${meetDates(m)}${m.entered ? ` · entered in ${m.entries.length}` : ' · not entered yet'}` : 'Been and gone'}
                  {g.updates[0] ? ` · last rated ${g.updates[0].rating}/5` : ''}
                </span>
              </span>
              <span className="text-accent-400 text-sm">›</span>
            </Link>
          )
        }) : <p className="text-sm text-pool-400">None yet. Open a gala below and tap &ldquo;Aim at this gala&rdquo;.</p>}
      </Card>

      <GoalsBoard goals={goals.own_goals.filter(g => g.kind === 'racing')} kind="racing" title="Racing goals"
        onChanged={reload} placeholder="e.g. 100 Free under 58.5 SC by the Winter Open" />
      <CoachGoals goals={goals.coach_goals} />

      <Card>
        {cal ? <MeetCalendar meets={cal.meets} onPick={isPreview() ? null : aim} picked={picked} /> : <Loading />}
      </Card>

      {home?.last_meet && <LastMeet last={home.last_meet} />}
    </>
  )
}

/** The latest gala, each race with a note button right by it. */
export function LastMeet({ last }) {
  const [swimNotes, reload] = useNoteCounts('swim')
  return (
    <Card title="Last meet" aside={`${last.name} · ${dateRange(last.date, last.date_to)}`}>
      <div className="space-y-2">
        {last.swims.map(s => (
          <div key={s.id} className="grid grid-cols-[minmax(0,1fr)_64px_40px_auto] gap-2 items-center text-sm">
            <span className="text-pool-200 truncate">{s.event_name || s.event}{s.round ? ` · ${s.round}` : ''}</span>
            <strong className="text-right tabular-nums text-pool-100">{formatTime(s.time_seconds)}</strong>
            {s.pb === true
              ? <span className="text-[10px] font-extrabold text-center text-white bg-emerald-700 py-0.5">PB</span>
              : s.vs_best != null
                ? <span className="text-xs text-center text-pool-400">+{s.vs_best.toFixed(2)}</span>
                : <span />}
            <NoteButton kind="swim" refObj={{ swim_id: s.id }} count={swimNotes[`swim:${s.id}`]} onChange={reload} label="Note" />
          </div>
        ))}
      </div>
      <Link to="/me/times" className="block text-xs font-semibold text-accent-400">Every race, splits and the charts in Times →</Link>
    </Card>
  )
}
