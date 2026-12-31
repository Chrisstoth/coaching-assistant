import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import HelpLink from '../components/HelpLink'
import { api, whenAwake } from '../api'
import {
  PERIODS, dayLabel, filterRows, isMoved, isUnfinished, movesFor, needsChecking, periodRange, slotNote, sortRows, squadsOf,
  withSuggestions,
} from '../sessionMoves'
import { useLevelWords } from '../components/SessionPresentationProvider'

/* Every session the coach has written, in one table. Edit mode sends plans to other
   timetable sessions: pick as many as you like, see exactly what will happen, then move
   them all together. */

const field = 'bg-pool-700 border border-pool-600 rounded px-2.5 py-2 text-xs text-pool-100'
const clock = r => (r.start_time ? `${r.start_time}${r.end_time ? `–${r.end_time}` : ''}` : '')
const onSession = r => (r.on_timetable ? `${r.slot_label}${r.slot_label?.includes(r.slot_time) ? '' : ` ${r.slot_time}`}`
  : r.lost ? 'Not on the calendar' : 'Outside the timetable')

function Chips({ row }) {
  const chips = [
    row.status === 'cancelled' && ['Cancelled', 'text-red-300 border-red-800/60'],
    row.status === 'completed' && ['Done', 'text-emerald-300 border-emerald-700/50'],
    row.status !== 'completed' && row.plan_ready && ['Ready', 'text-teal-200 border-teal-600/50'],
    row.register_taken && ['Register', 'text-pool-300 border-pool-600'],
  ].filter(Boolean)
  return chips.map(([text, style]) => (
    <span key={text} className={`inline-block text-[11px] font-semibold rounded border px-1.5 py-0.5 mr-1 ${style}`}>{text}</span>
  ))
}

function CheckNote({ row }) {
  if (!needsChecking(row)) return null
  return (
    <p className="text-[11px] text-amber-200 mt-1">
      {row.lost ? `Dated ${dayLabel(row.date)}, but attached to ${row.slot_label}, so the calendar can't show it.`
        : `Its time is ${row.start_time}, but it's on ${onSession(row)}.`}
    </p>
  )
}

/* Where a plan is, and where it should go. */
function Assign({ row, rows, pick, picks, days, loadDay, onPick }) {
  const date = pick?.date || row.date
  const options = days[date]
  const moved = isMoved(row, pick)
  useEffect(() => { loadDay(date) }, [date, loadDay])

  const value = pick ? pick.pool_slot_id || '' : row.on_timetable ? row.pool_slot_id : ''
  const chosen = (options || []).find(o => o.pool_slot_id === Number(value))
  const note = chosen && moved ? slotNote(chosen, row, rows, picks, date) : ''
  const name = row.title || 'Untitled plan'
  return (
    <div className="space-y-1.5">
      <div className="flex gap-1.5 flex-wrap">
        <input type="date" value={date} aria-label={`Date for ${name}`} className={`${field} w-[8.6rem] ${moved ? 'border-accent-500' : ''}`}
          onChange={e => {
            if (!e.target.value) return
            onPick(e.target.value === row.date && row.on_timetable ? undefined : { date: e.target.value, pool_slot_id: null })
          }} />
        <select value={value} aria-label={`Session for ${name}`} className={`${field} flex-1 min-w-[8rem] ${moved ? 'border-accent-500' : ''}`}
          onChange={e => onPick(e.target.value ? { date, pool_slot_id: Number(e.target.value) } : undefined)}>
          {!value && <option value="">{!options ? 'Loading…' : options.length ? 'Choose a session…' : 'No sessions that day'}</option>}
          {value && !options && <option value={value}>{row.on_timetable && !pick ? onSession(row) : 'Loading…'}</option>}
          {(options || []).map(o => (
            <option key={o.pool_slot_id} value={o.pool_slot_id} disabled={o.cancelled}>
              {o.label}{o.label.includes(o.time) ? '' : ` ${o.time}`} · {slotNote(o, row, rows, picks, date)}
            </option>
          ))}
        </select>
      </div>
      {(moved || isUnfinished(pick)) && (
        <p className={`text-[11px] ${isUnfinished(pick) ? 'text-amber-200' : 'text-accent-300'}`}>
          {isUnfinished(pick) ? 'Choose which session.' : note.startsWith('swaps') ? `Moves here and ${note}.` : 'Moves here.'}{' '}
          <button type="button" onClick={() => onPick(undefined)} className="underline text-pool-300">Undo</button>
        </p>
      )}
      {!pick && row.suggestion && (
        <button type="button" onClick={() => onPick({ date: row.suggestion.date, pool_slot_id: row.suggestion.pool_slot_id })}
          className="text-[11px] font-semibold text-amber-200 border border-amber-700/60 rounded px-2 py-1 text-left">
          Move to {row.suggestion.place}
        </button>
      )}
    </div>
  )
}

function SortHead({ k, sort, setSort, children, className = '' }) {
  const on = sort.key === k
  return (
    <th scope="col" aria-sort={on ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none'} className={`px-3 py-2 font-semibold ${className}`}>
      <button type="button" className={`!px-0 ${on ? 'text-pool-100' : ''}`} onClick={() => setSort({ key: k, dir: on ? -sort.dir : 1 })}>
        {children}{on ? (sort.dir > 0 ? ' ↑' : ' ↓') : ''}
      </button>
    </th>
  )
}

/* What will happen, before any of it does. */
function Review({ steps, error, busy, onRegister, onApply, onClose }) {
  const box = useRef(null)
  useEffect(() => { box.current?.focus() }, [])
  useEffect(() => {
    const key = e => { if (e.key === 'Escape' && !busy) onClose() }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [busy, onClose])
  const count = steps ? steps.length : 0
  return (
    <div className="fixed inset-0 z-[60] flex items-end md:items-center justify-center bg-black/60" onClick={() => !busy && onClose()}>
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Review the moves" onClick={e => e.stopPropagation()}
        className="bg-pool-900 border border-pool-700 rounded-t-2xl md:rounded-2xl w-full max-w-xl max-h-[88vh] flex flex-col outline-none">
        <p className="px-4 pt-4 pb-2 text-sm font-semibold text-pool-100">
          {error ? "This can't be moved yet" : steps ? `${count} plan${count === 1 ? '' : 's'} will move` : 'Checking…'}
        </p>
        <div className="px-4 pb-3 space-y-2 overflow-y-auto">
          {error && <p role="alert" className="text-sm text-amber-200">{error}</p>}
          {(steps || []).map(s => (
            <div key={s.session_id} className="bg-pool-800 rounded-lg px-3 py-2.5 text-xs space-y-1">
              <p className="text-sm font-medium text-pool-100">
                {s.title}{s.swapped && <span className="ml-2 text-[11px] font-semibold text-accent-300">swapped to make room</span>}
              </p>
              <p className="text-pool-300">{s.from} <span aria-label="to">→</span> <b className="text-pool-100">{s.to}</b></p>
              {s.register_can_go && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1" role="group" aria-label={`The ${s.happened}`}>
                  <span className="text-pool-400">The {s.happened}:</span>
                  {[[true, 'Goes with the plan'], [false, 'Stays there']].map(([goes, text]) => (
                    <button key={text} type="button" disabled={busy} aria-pressed={s.register_goes === goes} onClick={() => onRegister(s.session_id, goes)}
                      className={`rounded px-2.5 py-1.5 font-semibold ${s.register_goes === goes ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-300'}`}>{text}</button>
                  ))}
                </div>
              )}
              {s.warnings.map(w => <p key={w} className="text-amber-200">{w}</p>)}
            </div>
          ))}
        </div>
        <div className="flex gap-2 justify-end px-4 py-3 border-t border-pool-700">
          <button type="button" onClick={onClose} disabled={busy} className="px-4 py-2.5 text-sm text-pool-300">Back</button>
          {!error && (
            <button type="button" onClick={onApply} disabled={busy || !steps}
              className="rounded bg-accent-600 px-4 py-2.5 text-sm font-semibold text-on-accent disabled:opacity-50">
              {busy ? 'Moving…' : count === 1 ? 'Move it' : 'Move them'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

export default function WrittenSessions() {
  const lw = useLevelWords()
  const [params] = useSearchParams()
  const wanted = Number(params.get('move')) || null        // opened from a session, to move that one
  const [rows, setRows] = useState(null)
  const [state, setState] = useState('loading')            // loading | waking | ready | failed
  const [period, setPeriod] = useState(wanted ? 'all' : 'near')
  const [find, setFind] = useState('')
  const [squad, setSquad] = useState('')
  const [check, setCheck] = useState(false)
  const [only, setOnly] = useState(wanted)
  const [sort, setSort] = useState({ key: 'when', dir: 1 })
  const [editing, setEditing] = useState(Boolean(wanted))
  const [picks, setPicks] = useState({})
  const [days, setDays] = useState({})
  const asked = useRef(new Set())
  const [review, setReview] = useState(null)               // null, or { steps, error, busy }
  const [done, setDone] = useState('')

  const load = useCallback(async () => {
    setState('loading')
    try {
      const res = await whenAwake(() => api.getWrittenSessions(periodRange(period)), { onWaking: () => setState('waking') })
      asked.current = new Set()
      setDays({})
      setRows(res.sessions)
      setState('ready')
    } catch {
      setState('failed')
    }
  }, [period])
  useEffect(() => { load() }, [load])

  const loadDay = useCallback(date => {
    if (asked.current.has(date)) return
    asked.current.add(date)
    api.getMoveDay(date).then(list => setDays(d => ({ ...d, [date]: list }))).catch(() => { asked.current.delete(date) })
  }, [])

  const all = rows || []
  const moves = movesFor(all, picks)
  const unfinished = all.filter(r => isUnfinished(picks[r.id])).length
  const toCheck = all.filter(needsChecking).length
  const fixable = all.filter(r => r.suggestion && !picks[r.id]).length
  const shown = useMemo(() => {
    const list = only ? all.filter(r => r.id === only) : filterRows(all, { find, squad, check })
    return sortRows(list, sort)
  }, [rows, only, find, squad, check, sort]) // eslint-disable-line react-hooks/exhaustive-deps
  const squads = squadsOf(all)
  const dirty = moves.length + unfinished > 0

  useEffect(() => {
    if (!dirty) return undefined
    const warn = e => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const pick = (id, value) => setPicks(p => {
    const next = { ...p }
    if (value === undefined) delete next[id]
    else next[id] = value
    return next
  })
  const stopEditing = () => {
    if (dirty && !window.confirm("Leave without moving anything? Your choices won't be kept.")) return
    setPicks({}); setEditing(false); setOnly(null)
  }

  const openReview = async (using = picks) => {
    setReview({ steps: null })
    try { setReview({ steps: (await whenAwake(() => api.reviewSessionMoves(movesFor(all, using)))).steps }) }
    catch (e) { setReview({ steps: null, error: e.message || "Couldn't check the moves. Try again." }) }
  }
  const setRegister = async (id, goes) => {
    const next = { ...picks, [id]: { ...picks[id], with_register: goes } }
    setPicks(next)
    setReview(r => ({ ...r, busy: true }))
    await openReview(next)
  }
  const apply = async () => {
    const steps = review.steps
    setReview({ steps, busy: true })
    try {
      await api.applySessionMoves(moves, steps)
    } catch (e) {
      // Nothing moves in part: show the table as it really is now.
      setReview({ steps: null, error: e.message || "Couldn't move them." })
      load()
      return
    }
    setReview(null); setPicks({}); setEditing(false); setOnly(null)
    setDone(steps.length === 1 ? `Moved “${steps[0].title}” to ${steps[0].to}.` : `${steps.length} plans moved.`)
    load()
  }

  const editCell = row => (
    <Assign row={row} rows={all} pick={picks[row.id]} picks={picks} days={days} loadDay={loadDay} onPick={v => pick(row.id, v)} />
  )
  const title = row => (
    <Link to={`/builder/${row.id}?view=edit`} className="text-sm font-medium text-pool-100 hover:underline">{row.title || 'Untitled plan'}</Link>
  )

  return (
    <div className={`px-4 pt-4 space-y-4 max-w-6xl mx-auto ${editing ? 'pb-28' : 'pb-6'}`}>
      <header className="flex items-center gap-3">
        <Link to="/plan" onClick={e => { if (dirty && !window.confirm("Leave without moving anything? Your choices won't be kept.")) e.preventDefault() }}
          className="text-pool-400 text-2xl leading-none" aria-label="Back to Plan">‹</Link>
        <h1 className="text-lg font-bold flex-1">Written sessions</h1>
        <HelpLink topic="moving" />
        {editing
          ? <button type="button" onClick={stopEditing} className="rounded border border-pool-600 px-3 py-2 text-xs font-semibold text-pool-200">Stop editing</button>
          : <button type="button" onClick={() => { setDone(''); setEditing(true) }} disabled={!all.length}
            className="rounded bg-accent-600 px-4 py-2 text-xs font-semibold text-on-accent disabled:opacity-40">Edit</button>}
      </header>

      {done && <p role="status" className="rounded-lg border border-emerald-800/50 bg-emerald-950/25 px-3 py-2.5 text-sm text-emerald-200">{done}</p>}

      {only ? (
        <p className="text-xs text-pool-400">Choose where this plan should go.{' '}
          <button type="button" onClick={() => setOnly(null)} className="font-semibold text-accent-400">Show every session</button></p>
      ) : (
        <>
          {editing && <p className="text-xs text-pool-400">Pick a date and session for each plan that&apos;s in the wrong place. Nothing moves until you&apos;ve reviewed it.</p>}
          <div className="flex gap-2 flex-wrap">
            <input value={find} onChange={e => setFind(e.target.value)} placeholder="Find a session…" aria-label="Find a session" className={`${field} flex-1 min-w-[9rem]`} />
            <select value={period} onChange={e => setPeriod(e.target.value)} aria-label="Dates" className={field} disabled={dirty}
              title={dirty ? 'Move or undo your choices first' : undefined}>
              {PERIODS.map(p => <option key={p.key} value={p.key}>{p.label}</option>)}
            </select>
            {squads.length > 1 && (
              <select value={squad} onChange={e => setSquad(e.target.value)} aria-label="Squad" className={field}>
                <option value="">All {lw.squads}</option>
                {squads.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            )}
          </div>
          {toCheck > 0 && (
            <div className="rounded-lg border border-amber-700/40 bg-amber-900/15 px-3 py-2.5 flex items-center gap-3 flex-wrap text-xs">
              <p className="text-amber-100 flex-1 min-w-[12rem]">
                {toCheck === 1 ? "1 plan's date or time doesn't" : `${toCheck} plans have a date or time that doesn't`} fit the session {toCheck === 1 ? "it's" : "they're"} on.
              </p>
              <button type="button" aria-pressed={check} onClick={() => setCheck(c => !c)} className="font-semibold text-amber-200">{check ? 'Show all' : 'Show only these'}</button>
              {fixable > 0 && (
                <button type="button" onClick={() => { setDone(''); setEditing(true); setPicks(p => withSuggestions(all, p)) }}
                  className="rounded border border-amber-600/60 px-3 py-1.5 font-semibold text-amber-100">
                  Pick the right session{fixable === 1 ? '' : 's'} for me
                </button>
              )}
            </div>
          )}
        </>
      )}

      {state === 'failed' && (
        <p className="text-sm text-pool-200">Couldn&apos;t load the sessions.{' '}
          <button type="button" onClick={load} className="font-semibold text-accent-400">Try again</button></p>
      )}
      {state !== 'failed' && rows === null && (
        <p className="text-sm text-pool-400">{state === 'waking' ? 'Waking the server. This can take up to a minute…' : 'Loading…'}</p>
      )}
      {rows !== null && state !== 'failed' && shown.length === 0 && (
        <p className="text-sm text-pool-400 py-6 text-center">{all.length ? 'No written sessions match.' : 'No written sessions in these dates.'}</p>
      )}

      {shown.length > 0 && (
        <>
          <table className="hidden md:table w-full text-left text-xs bg-pool-800 rounded-xl">
            <thead className="text-pool-400 border-b border-pool-700">
              <tr>
                <SortHead k="when" sort={sort} setSort={setSort} className={editing ? 'w-[24rem]' : ''}>Session</SortHead>
                <SortHead k="plan" sort={sort} setSort={setSort}>Plan</SortHead>
                <SortHead k="time" sort={sort} setSort={setSort}>Time</SortHead>
                {squads.length > 1 && <SortHead k="squad" sort={sort} setSort={setSort}>Squad</SortHead>}
                <SortHead k="metres" sort={sort} setSort={setSort}>Metres</SortHead>
                <th scope="col" className="px-3 py-2 font-semibold">State</th>
              </tr>
            </thead>
            <tbody>
              {shown.map(r => (
                <tr key={r.id} className={`border-b border-pool-700/60 last:border-0 align-top ${isMoved(r, picks[r.id]) ? 'bg-accent-900/30' : ''}`}>
                  <td className="px-3 py-2.5">
                    {editing ? editCell(r) : (
                      <>
                        <p className="text-sm text-pool-100">{dayLabel(r.date)}</p>
                        <p className={r.lost ? 'text-amber-200' : 'text-pool-400'}>{onSession(r)}</p>
                      </>
                    )}
                  </td>
                  <td className="px-3 py-2.5 max-w-[22rem]">
                    {title(r)}
                    <p className="text-pool-400 line-clamp-2">{[r.aims, r.groups.join(', ')].filter(Boolean).join(' · ')}</p>
                    <CheckNote row={r} />
                  </td>
                  <td className={`px-3 py-2.5 whitespace-nowrap tabular-nums ${r.suggestion ? 'text-amber-200' : 'text-pool-300'}`}>{clock(r)}</td>
                  {squads.length > 1 && <td className="px-3 py-2.5 text-pool-300">{r.squad}</td>}
                  <td className="px-3 py-2.5 text-pool-300 tabular-nums">{r.metres ? r.metres.toLocaleString('en-GB') : ''}</td>
                  <td className="px-3 py-2.5"><Chips row={r} /></td>
                </tr>
              ))}
            </tbody>
          </table>

          <ul className="md:hidden space-y-2">
            {shown.map(r => (
              <li key={r.id} className={`rounded-xl px-3 py-3 space-y-2 ${isMoved(r, picks[r.id]) ? 'bg-accent-900/40' : 'bg-pool-800'}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    {title(r)}
                    <p className="text-xs text-pool-400">
                      {dayLabel(r.date)} · <span className={r.lost ? 'text-amber-200' : ''}>{onSession(r)}</span>
                      {clock(r) && ` · ${clock(r)}`}{r.metres ? ` · ${r.metres.toLocaleString('en-GB')} m` : ''}
                    </p>
                  </div>
                  <div className="shrink-0"><Chips row={r} /></div>
                </div>
                <CheckNote row={r} />
                {editing && editCell(r)}
              </li>
            ))}
          </ul>
        </>
      )}

      {editing && (
        <div className="fixed bottom-16 left-0 right-0 z-40 bg-pool-900/95 backdrop-blur border-t border-pool-700 px-4 py-2.5">
          <div className="max-w-6xl mx-auto flex items-center gap-3">
            <p className="text-xs text-pool-300 flex-1" role="status">
              {moves.length ? `${moves.length} plan${moves.length === 1 ? '' : 's'} to move` : 'Nothing to move yet'}
              {unfinished > 0 && <span className="text-amber-200"> · {unfinished} still need{unfinished === 1 ? 's' : ''} a session</span>}
            </p>
            {dirty && <button type="button" onClick={() => setPicks({})} className="text-xs text-pool-400 px-2 py-2">Undo all</button>}
            <button type="button" onClick={() => openReview()} disabled={!moves.length || unfinished > 0}
              className="rounded bg-accent-600 px-4 py-2.5 text-sm font-semibold text-on-accent disabled:opacity-40">Review</button>
          </div>
        </div>
      )}

      {review && (
        <Review steps={review.steps} error={review.error} busy={Boolean(review.busy)} onRegister={setRegister} onApply={apply} onClose={() => setReview(null)} />
      )}
    </div>
  )
}
