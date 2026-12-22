import { useEffect, useState } from 'react'
import { me } from '../../swimmerApi'
import { blockSpans, dateRange, km } from '../../swimmerView'
import { Card, Loading, PageHead, useMine } from './ui'
import { NoteButton, useNoteCounts } from './notes'

const BLOCK_SHADES = ['#5b7fb5', '#2f6fde', '#b3261e', '#6b3fa0', '#0f766e', '#a16207']
const PARTS = [['aer', 'Aerobic'], ['ana', 'Anaerobic · endurance'], ['spd', 'Anaerobic · speed']]
const pct = v => `${Math.round((v || 0) * 100)}%`

/** The coach's season plan, read-only, with only their own line on it. Load is the
 * planner's own figure: how hard the week should feel, not how far they'll swim. */
export default function SwimmerPlan() {
  const { data, error } = useMine(() => me.plan())
  const [sel, setSel] = useState(null)
  const [weekNotes, reloadWeeks] = useNoteCounts('week')
  const [meetNotes, reloadMeets] = useNoteCounts('meet')
  useEffect(() => {
    if (!data?.available || sel !== null) return
    const today = new Date().toLocaleDateString('en-CA')
    const over = data.weeks.length && today > data.weeks[data.weeks.length - 1].week_end
    setSel(data.this_week ?? (over ? data.weeks.length - 1 : 0))
  }, [data, sel])

  if (!data) return <Loading error={error} />
  if (!data.available) {
    return (
      <>
        <PageHead kicker="Season plan" title="Not on the plan yet" />
        <Card><p className="text-sm text-pool-400">Your coach hasn&apos;t put you on this season&apos;s plan yet.</p></Card>
      </>
    )
  }

  const { weeks, meets } = data
  const spans = blockSpans(weeks)
  const shade = Object.fromEntries([...new Set(weeks.map(w => w.block))].map((b, i) => [b, BLOCK_SHADES[i % BLOCK_SHADES.length]]))
  const top = Math.max(1.1, ...weeks.map(w => w.load || 0))
  const meetWeek = m => weeks.find(w => w.week_start <= m.date && m.date <= w.week_end)?.i
  const meetsIn = i => meets.filter(m => meetWeek(m) === i)
  const w = weeks[sel ?? 0] || weeks[0]
  const groups = [
    ['soon', 'Coming up', 'The next three months'],
    ['future', 'Future', 'Three months away or more'],
    ['past', 'Been and gone', null],
  ]

  return (
    <>
      <PageHead kicker={`Season plan${data.squad ? ` · ${data.squad}` : ''}`} title="Just your line">
        The coach&apos;s planner, read-only, with only you on it.
      </PageHead>

      <Card title="Load · how hard each week should feel">
        <div className="flex gap-[2px] text-[9px] font-bold text-white text-center">
          {spans.map(s => (
            <span key={s.first} className="py-1 truncate" style={{ flex: s.weeks, background: shade[s.block] }} title={s.block}>{s.block}</span>
          ))}
        </div>
        <div className="relative flex items-end gap-[2px] h-32">
          <span className="absolute inset-x-0 border-t border-dashed border-pool-500 pointer-events-none"
            style={{ bottom: `${(1 / top) * 100}%` }} aria-hidden="true" />
          {weeks.map(x => (
            <button key={x.i} type="button" onClick={() => setSel(x.i)} aria-label={`Week ${x.i + 1}: load ${pct(x.load)}`}
              className={`flex-1 min-w-0 h-full flex flex-col justify-end ${x.i === w.i ? 'outline outline-2 outline-accent-400 outline-offset-1' : ''}`}>
              <span className="block w-full" style={{ height: `${((x.load || 0) / top) * 100}%`, background: shade[x.block], opacity: x.i === w.i ? 1 : 0.75 }} />
            </button>
          ))}
        </div>
        <div className="flex gap-[2px] h-3">
          {weeks.map(x => (
            <span key={x.i} className="flex-1 flex justify-center">
              {meetsIn(x.i).length > 0 && (
                <span className="w-2 h-2 bg-orange-500" style={{ opacity: meetsIn(x.i).every(m => m.when === 'past' && !m.swam) ? 0.35 : 1 }} />
              )}
            </span>
          ))}
        </div>
        <div className="flex flex-wrap gap-x-3 text-[11px] text-pool-300">
          <span className="inline-flex items-center gap-1.5"><span className="w-4 border-t border-dashed border-pool-400" />A full week (100%)</span>
          <span className="inline-flex items-center gap-1.5"><span className="lw-mark" style={{ '--mark': '#f97316' }} />Meet</span>
        </div>
      </Card>

      <div className="flex gap-2">
        <button type="button" disabled={w.i === 0} onClick={() => setSel(w.i - 1)} className="desk-btn w-14" aria-label="Previous week">‹</button>
        <div className="flex-1 flex items-center justify-center text-sm font-bold text-pool-100">
          Week {w.i + 1} · {dateRange(w.week_start, w.week_end)}
        </div>
        <button type="button" disabled={w.i === weeks.length - 1} onClick={() => setSel(w.i + 1)} className="desk-btn w-14" aria-label="Next week">›</button>
      </div>

      <Card title={w.block || 'Week'} aside={w.code}>
        <p className="text-2xl font-extrabold text-pool-100">{pct(w.load)} <span className="text-sm font-semibold text-pool-400">load</span></p>
        <p className="text-xs text-pool-400">How hard this week should feel. 100% is a full, normal week{w.away ? '; lower because you were away' : ''}{w.camp ? '; a camp week' : ''}.</p>
        {w.parts && (
          <div className="space-y-1 pt-1">
            {PARTS.map(([k, label]) => (
              <div key={k} className="flex items-center gap-2 text-xs">
                <span className="w-40 text-pool-300">{label}</span>
                <span className="h-2 bg-pool-400" style={{ width: `${Math.min(100, (w.parts[k] || 0) * 80)}px` }} />
                <span className="text-pool-400">{pct(w.parts[k])}</span>
              </div>
            ))}
          </div>
        )}
        {w.focus && <p className="text-sm text-pool-200 pt-1"><b>Focus:</b> {w.focus}</p>}
        <p className="text-sm text-pool-200">
          <b>You swam:</b> {w.swum_metres == null ? 'not yet' : w.swum_sessions ? `${w.swum_sessions} session${w.swum_sessions === 1 ? '' : 's'}, ${km(w.swum_metres)}` : 'nothing logged'}
        </p>
        {meetsIn(w.i).length ? meetsIn(w.i).map(m => (
          <div key={m.id} className="flex items-center justify-between gap-3">
            <p className="text-sm text-pool-300">Meet this week: <b className="text-pool-100">{m.name}</b>, {dateRange(m.date, m.date_to)}</p>
            <NoteButton kind="meet" refObj={{ meet_id: m.id }} count={meetNotes[`meet:${m.id}`]} onChange={reloadMeets} />
          </div>
        )) : <p className="text-sm text-pool-400">No meet this week</p>}
        <div className="pt-1">
          <NoteButton kind="week" refObj={{ date: w.week_start }} count={weekNotes[`week:${w.week_start}`]} onChange={reloadWeeks}
            label="Note on this week" className="w-full" />
        </div>
      </Card>

      {groups.map(([when, title, aside]) => {
        const list = meets.filter(m => m.when === when)
        if (!list.length) return null
        return (
          <Card key={when} title={title} aside={aside}>
            {list.map(m => <MeetRow key={m.id} meet={m} week={meetWeek(m)} selected={meetWeek(m) === w.i} onPick={setSel} />)}
          </Card>
        )
      })}
      {!meets.length && <Card title="Meets"><p className="text-sm text-pool-400">No meets on the calendar this season yet.</p></Card>}
      <p className="px-1 text-xs text-pool-400">The plan can change as the season goes.</p>
    </>
  )
}

function MeetRow({ meet: m, week, selected, onPick }) {
  const faded = m.when === 'past' && !m.swam
  const tag = m.when === 'past' ? (m.swam ? 'swum' : 'not swum') : m.entered ? 'entered' : null
  return (
    <button type="button" disabled={week == null} onClick={() => onPick(week)}
      className={`w-full grid grid-cols-[10px_minmax(0,1fr)_auto] gap-2 items-center py-1.5 px-1 text-left text-sm ${selected ? 'bg-pool-700' : ''}`}
      style={{ opacity: faded ? 0.45 : 1 }}>
      <span className="w-2 h-2 bg-orange-500" />
      <span className="min-w-0">
        <b className="text-pool-100">{m.name}</b>
        {week != null && <span className="text-pool-400"> · wk {week + 1}</span>}
        {m.entered && m.entries.length > 0 && m.when !== 'past' && (
          <span className="block text-xs text-pool-400 truncate">{m.entries.map(e => e.event).join(', ')}</span>
        )}
      </span>
      <span className="text-right">
        <span className="block text-pool-300">{dateRange(m.date, m.date_to)}</span>
        {tag && <span className={`block text-[11px] font-bold ${tag === 'entered' ? 'text-accent-400' : 'text-pool-400'}`}>{tag}</span>}
      </span>
    </button>
  )
}
