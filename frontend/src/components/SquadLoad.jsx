import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { addUp } from '../squadLoad'
import { ZONES } from './SwimmerLoad'

const MOST = 4
const COLOURS = ['bg-accent-500', 'bg-orange-500', 'bg-teal-500', 'bg-purple-500']
const SPANS = [[1, 'Week'], [4, '4 weeks'], [8, '8 weeks']]
const SORTS = [['percent', 'Share of group'], ['metres', 'Distance'], ['sessions', 'Sessions'], ['metres_per_hour', 'Metres an hour'], ['name', 'Name']]

const short = iso => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
const km = m => (m ? `${(m / 1000).toFixed(1)} km` : '—')
const number = m => (m ? m.toLocaleString('en-GB') : '—')
const chip = on => `shrink-0 rounded px-3 py-1 text-xs border ${on ? 'border-accent-500 text-pool-100' : 'border-pool-700 text-pool-400'}`

function Compare({ people, weekIndex, onRemove }) {
  const [span, setSpan] = useState(1)
  // Weeks come newest first; the span runs back from the week being looked at.
  const totals = people.map(p => addUp(p.weeks.slice(weekIndex, weekIndex + span)))
  const chart = people[0].weeks.map((w, i) => i).reverse()
  const most = Math.max(1, ...people.flatMap(p => p.weeks.map(w => w.metres)))
  const zones = ZONES.filter(([key]) => totals.some(t => t.zones[key] > 0))

  const row = (label, cells) => (
    <tr key={label} className="border-t border-pool-700">
      <th className="text-left font-normal text-pool-400 py-1.5 pr-2">{label}</th>
      {cells.map((cell, i) => <td key={people[i].id} className="text-right text-pool-100 py-1.5 pl-2 whitespace-nowrap">{cell}</td>)}
    </tr>
  )

  return (
    <section className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        {people.map((p, i) => (
          <button key={p.id} type="button" onClick={() => onRemove(p.id)} aria-label={`Stop comparing ${p.name}`}
            className="inline-flex items-center gap-1.5 text-sm text-pool-100">
            <span className={`w-2 h-2 ${COLOURS[i]}`} />{p.name}<span className="text-pool-500">×</span>
          </button>
        ))}
      </div>

      <p className="text-xs text-pool-500">Distance by week, tallest {km(most)}</p>
      <div className="flex items-end gap-2 h-28">
        {chart.map(i => (
          <div key={i} className="flex-1 min-w-0 h-full flex flex-col justify-end gap-1">
            <div className="flex-1 flex items-end gap-px">
              {people.map((p, n) => (
                <span key={p.id} title={`${p.name}: ${km(p.weeks[i].metres)}`} className={`flex-1 ${COLOURS[n]}`}
                  style={{ height: `${(p.weeks[i].metres / most) * 100}%` }} />
              ))}
            </div>
            <span className={`text-[10px] text-center ${i === weekIndex ? 'text-pool-100' : 'text-pool-500'}`}>
              {short(people[0].weeks[i].week).split(' ')[0]}
            </span>
          </div>
        ))}
      </div>

      <div className="flex gap-2">
        {SPANS.map(([weeks, label]) => (
          <button key={weeks} type="button" onClick={() => setSpan(weeks)} className={chip(span === weeks)}>{label}</button>
        ))}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr>
              <th />
              {people.map((p, i) => (
                <th key={p.id} className="text-right font-medium text-pool-300 pl-2 pb-1 whitespace-nowrap">
                  <span className={`inline-block w-2 h-2 mr-1.5 ${COLOURS[i]}`} />{p.name.replace(/^(\S+)\s+(\S).*$/, '$1 $2')}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {row('Distance', totals.map(t => km(t.metres)))}
            {row('Of group distance', totals.map(t => t.percent == null ? '—' : `${t.percent}%`))}
            {row('Sessions', totals.map(t => t.sessions))}
            {row('Metres an hour', totals.map(t => number(t.metres_per_hour)))}
            {zones.map(([key, label]) => row(label, totals.map(t => t.zones[key]
              ? <>{number(t.zones[key])} <span className="text-pool-500">{Math.round(t.zones[key] / t.metres * 100)}%</span></>
              : '—')))}
            {totals.some(t => t.uw_focus > 0) && row('Swims with underwater work', totals.map(t => number(t.uw_focus)))}
            {totals.some(t => t.without_distance > 0) && row('Sessions with no plan', totals.map(t => t.without_distance || '—'))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

const percent = week => (week.target ? Math.round(week.metres / week.target * 100) : null)
const squadName = s => s.squad || 'No squad'

function Row({ swimmer, week, on, full, onToggle }) {
  const share = swimmer.status === 'occasional' ? null : percent(week)
  return (
    <div className="bg-pool-800 rounded-xl px-3 py-2 space-y-1.5">
      <div className="flex items-center gap-3">
        <input type="checkbox" checked={on} disabled={!on && full} onChange={() => onToggle(swimmer.id)}
          aria-label={`Compare ${swimmer.name}`} className="w-5 h-5 shrink-0" />
        <Link to={`/swimmers/${swimmer.id}`} className="flex-1 min-w-0">
          <span className="block text-sm text-pool-100 truncate">{swimmer.name}</span>
          <span className="block text-xs text-pool-500">
            {km(week.metres)} · {week.sessions} session{week.sessions === 1 ? '' : 's'}
            {week.metres_per_hour ? ` · ${number(week.metres_per_hour)} m an hour` : ''}
            {week.without_distance ? ` · ${week.without_distance} with no plan` : ''}
          </span>
        </Link>
        <span className="text-sm font-semibold text-pool-100 whitespace-nowrap">{share == null ? '—' : `${share}%`}</span>
      </div>
      {share != null && (
        <div className="h-1.5 bg-pool-700"><div className="h-full bg-accent-500" style={{ width: `${Math.min(100, share)}%` }} /></div>
      )}
    </div>
  )
}

export default function SquadLoad() {
  const [data, setData] = useState(null)
  const [squad, setSquad] = useState(null)
  const [weekIndex, setWeekIndex] = useState(0)
  const [sort, setSort] = useState('percent')
  const [picked, setPicked] = useState([])
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    api.getSquadLoad(8).then(found => {
      const all = found.swimmers
      // Start on the biggest squad, and the latest week anyone swam.
      const sizes = all.reduce((n, s) => n.set(squadName(s), (n.get(squadName(s)) || 0) + 1), new Map())
      setSquad([...sizes].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null)
      const latest = all[0]?.weeks.findIndex((_, i) => all.some(s => s.weeks[i].sessions))
      setWeekIndex(Math.max(0, latest ?? 0))
      setData(found)
    }).catch(() => setFailed(true))
  }, [])

  if (failed) return <p className="text-sm text-pool-400">Couldn&apos;t load the distance figures.</p>
  if (!data) return <p className="text-sm text-pool-500">Adding up the metres…</p>
  if (!data.swimmers.length) return <p className="text-sm text-pool-400">No swimmers yet.</p>

  const squads = [...new Set(data.swimmers.map(squadName))].sort()
  const inSquad = data.swimmers.filter(s => squadName(s) === squad)
  const weeks = data.swimmers[0].weeks
  const value = s => sort === 'percent' ? percent(s.weeks[weekIndex]) : s.weeks[weekIndex][sort]
  const ordered = list => [...list].sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name)
    : (value(b) || 0) - (value(a) || 0) || a.name.localeCompare(b.name))
  const visiting = inSquad.filter(s => s.status === 'occasional')
  const members = inSquad.filter(s => s.status !== 'occasional')
  const sections = [
    ...data.groups.map(g => ({ ...g, swimmers: members.filter(s => s.weeks[weekIndex].group_id === g.id) })),
    { id: 'none', name: 'Not in a group', swimmers: members.filter(s => !data.groups.some(g => g.id === s.weeks[weekIndex].group_id)) },
    { id: 'visiting', name: 'Uni / visiting', swimmers: visiting },
  ].filter(section => section.swimmers.length)
  const people = picked.map(id => inSquad.find(s => s.id === id)).filter(Boolean)
  const toggle = id => setPicked(now => now.includes(id) ? now.filter(x => x !== id) : now.length < MOST ? [...now, id] : now)

  return (
    <div className="space-y-3">
      {squads.length > 1 && (
        <div className="flex flex-wrap gap-2">
          {squads.map(name => (
            <button key={name} type="button" onClick={() => { setSquad(name); setPicked([]) }} className={chip(squad === name)}>{name}</button>
          ))}
        </div>
      )}

      <div className="flex items-center justify-between">
        <button type="button" onClick={() => setWeekIndex(i => i + 1)} disabled={weekIndex >= weeks.length - 1}
          aria-label="Week before" className="px-3 py-1 text-pool-300 disabled:opacity-30">‹</button>
        <p className="text-sm font-semibold text-pool-100">Week of {short(weeks[weekIndex].week)}</p>
        <button type="button" onClick={() => setWeekIndex(i => i - 1)} disabled={weekIndex === 0}
          aria-label="Week after" className="px-3 py-1 text-pool-300 disabled:opacity-30">›</button>
      </div>

      {people.length > 1
        ? <Compare people={people} weekIndex={weekIndex} onRemove={toggle} />
        : <p className="text-xs text-pool-500">The percentage is how much of their group&apos;s distance each swimmer did. Tick two to {MOST} to compare them.</p>}

      <label className="flex items-center justify-end gap-2 text-xs text-pool-400">
        Order by
        <select value={sort} onChange={e => setSort(e.target.value)} className="bg-pool-800 border border-pool-700 rounded px-2 py-1">
          {SORTS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>

      {sections.map(section => {
        const whole = section.id === 'visiting' ? null : section.swimmers[0].weeks[weekIndex]
        return (
          <section key={section.id} className="space-y-1">
            <div className="flex items-baseline justify-between gap-3 pt-1">
              <h2 className="text-sm font-semibold text-pool-100">{section.name}</h2>
              {whole && (
                <p className="text-xs text-pool-400">
                  {whole.target
                    ? `${km(whole.target)} in ${whole.target_sessions} session${whole.target_sessions === 1 ? '' : 's'}`
                    : 'No sessions with distance'}
                </p>
              )}
            </div>
            {ordered(section.swimmers).map(s => (
              <Row key={s.id} swimmer={s} week={s.weeks[weekIndex]} on={picked.includes(s.id)}
                full={picked.length >= MOST} onToggle={toggle} />
            ))}
          </section>
        )
      })}
    </div>
  )
}
