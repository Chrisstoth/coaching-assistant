import { useEffect, useState } from 'react'
import { api } from '../api'
import { GoalForm, GoalLine, shortDate } from './GoalsCard'
import GoalSpark from './GoalSpark'
import GoalProgress from './GoalProgress'

// The coach's goals for one swimmer, of one kind (training or racing), laid out
// like the swimmer's own goals board: each goal with the coach's latest 1-5 read
// on it, the weeks as a line, and a quick update right there. Underneath, the
// goals the swimmer set for themselves of that kind, read-only. The coach's goals
// are still the one list the Season Planner shows and the athlete plan prints.

const WORDS = {
  training: { title: 'Training goals', placeholder: 'e.g. 10m underwater off every wall, or 1:04 aerobic 100 free' },
  racing: { title: 'Racing goals', placeholder: 'e.g. Sub 28.0 in 50 Fly by County Champs' },
}

function Rating({ value, title }) {
  return (
    <span className="h-9 w-9 shrink-0 flex items-center justify-center text-lg font-extrabold bg-pool-700 text-pool-100" title={title}>
      {value ?? '–'}
    </span>
  )
}

function lastLine(updates, who) {
  const latest = updates?.[0]
  return latest ? `${who} ${latest.rating}/5 · ${shortDate(latest.created_at)}` : 'No updates yet'
}

function CoachTile({ goal, options, busy, act, kind }) {
  const [mode, setMode] = useState(null)            // 'update' / 'edit' / 'history'
  const [rating, setRating] = useState(null)
  const [text, setText] = useState('')
  const latest = goal.updates?.[0]
  const close = () => { setMode(null); setRating(null); setText('') }

  if (mode === 'edit') {
    return (
      <GoalForm goal={goal} options={options} busy={busy} kind={kind} onCancel={close}
        onSave={body => act(() => api.updateGoal(goal.id, body)).then(ok => ok && close())}
        onRemove={() => { if (window.confirm('Remove this goal? It goes from the Season Planner too.')) act(() => api.deleteGoal(goal.id)) }} />
    )
  }
  return (
    <div className="py-2.5 border-b border-pool-700 last:border-0 space-y-1.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <GoalLine goal={goal} />
          <p className="text-xs text-pool-500">{lastLine(goal.updates, 'Your read')}</p>
        </div>
        <Rating value={latest?.rating} title="Your last read on it, out of 5" />
      </div>
      <GoalSpark updates={goal.updates} />
      {latest?.text && <p className="text-xs text-pool-300">&ldquo;{latest.text}&rdquo;</p>}

      {mode === 'update' ? (
        <div className="space-y-2 pt-1">
          <p className="text-xs text-pool-400">How close are they? 1 = not yet · 5 = there</p>
          <div role="group" aria-label="How close are they, 1 to 5" className="flex gap-1.5">
            {[1, 2, 3, 4, 5].map(n => (
              <button key={n} type="button" onClick={() => setRating(n)} aria-pressed={rating === n}
                className={`desk-btn desk-btn--sm flex-1 text-base ${rating === n ? 'desk-btn--primary' : ''}`}>{n}</button>
            ))}
          </div>
          <textarea value={text} onChange={e => setText(e.target.value)} maxLength={280} rows={2} aria-label="Update"
            placeholder="What you saw (optional)"
            className="w-full bg-pool-700 border border-pool-600 rounded-md p-2.5 text-sm text-pool-100 resize-none" />
          <div className="flex gap-2">
            <button type="button" onClick={close} className="desk-btn desk-btn--sm flex-1">Cancel</button>
            <button type="button" disabled={busy || !rating} className="desk-btn desk-btn--sm desk-btn--primary flex-1"
              onClick={() => act(() => api.addGoalUpdate(goal.id, { rating, text: text.trim() || null })).then(ok => ok && close())}>
              Save update
            </button>
          </div>
        </div>
      ) : (
        <div className="flex gap-2 pt-0.5">
          <button type="button" onClick={() => setMode('update')} className="desk-btn desk-btn--sm flex-1">Add an update</button>
          <button type="button" disabled={busy} onClick={() => act(() => api.updateGoal(goal.id, { achieved: true }))}
            className="desk-btn desk-btn--sm px-3" title="Mark achieved">Done ✓</button>
          <button type="button" onClick={() => setMode('edit')} className="desk-btn desk-btn--sm px-3">Edit</button>
        </div>
      )}

      {goal.updates?.length > 1 && (
        <details>
          <summary className="text-xs text-pool-400 cursor-pointer">All updates ({goal.updates.length})</summary>
          {goal.updates.map(u => (
            <div key={u.id} className="grid grid-cols-[28px_minmax(0,1fr)_auto] gap-2 items-center py-1 text-xs">
              <span className="h-7 flex items-center justify-center font-extrabold bg-pool-700 text-pool-100">{u.rating}</span>
              <span className="text-pool-300"><b className="text-pool-200">{shortDate(u.created_at)}</b>{u.text ? ` · ${u.text}` : ''}</span>
              <button type="button" aria-label="Remove this update" className="text-pool-500 hover:text-red-400 px-1"
                onClick={() => { if (window.confirm('Remove this update?')) act(() => api.deleteGoalUpdate(u.id)) }}>✕</button>
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

/** One of the swimmer's own goals: what they rate themselves, read-only. */
function TheirTile({ goal }) {
  const latest = goal.updates?.[0]
  return (
    <div className="py-2 border-b border-pool-700 last:border-0 space-y-1">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className={`text-sm font-medium ${goal.status === 'active' ? 'text-pool-100' : 'text-pool-400 line-through'}`}>{goal.label}</p>
          <p className="text-xs text-pool-400">
            {[goal.kind === 'land' && 'land', goal.by_when && `by ${goal.by_when}`, goal.status !== 'active' && goal.status, lastLine(goal.updates, 'They say')].filter(Boolean).join(' · ')}
          </p>
        </div>
        <Rating value={latest?.rating} title="Their last rating of themselves, out of 5" />
      </div>
      <GoalProgress goal={goal} none="No land training shared with you towards it yet." />
      <GoalSpark updates={goal.updates} />
      {latest?.text && <p className="text-xs text-pool-300">&ldquo;{latest.text}&rdquo;</p>}
      {goal.updates?.length > 1 && (
        <details>
          <summary className="text-xs text-pool-400 cursor-pointer">All their updates ({goal.updates.length})</summary>
          {goal.updates.map(u => (
            <p key={u.id} className="text-xs text-pool-300 py-0.5">
              <b className="text-pool-200">{shortDate(u.created_at)} · {u.rating}/5</b>{u.text ? ` · ${u.text}` : ''}
            </p>
          ))}
        </details>
      )}
    </div>
  )
}

export default function GoalBoard({ swimmerId, kind, firstName }) {
  const [data, setData] = useState(null)
  const [theirs, setTheirs] = useState(null)       // null: they've no sign-in, so no own goals to show
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(false)
  const words = WORDS[kind]
  const name = firstName || 'They'

  const load = () => api.getGoals(swimmerId).then(setData).catch(() => setData({ goals: [], events: [], all_events: [], meets: [] }))
  useEffect(() => {
    load()
    api.getSwimmerAccess(swimmerId)
      .then(r => setTheirs(r.access ? (r.own_goals || []) : null))
      .catch(() => setTheirs(null))
  }, [swimmerId])

  const act = async fn => {
    setBusy(true)
    try {
      await fn()
      await load()
      return true
    } catch (e) {
      alert('Could not save: ' + e.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  const mine = (data?.goals || []).filter(g => g.kind === kind)
  const open = mine.filter(g => !g.achieved)
  const done = mine.filter(g => g.achieved)
  const own = (theirs || []).filter(g => g.status !== 'suggested'
    && (kind === 'racing' ? ['racing', 'meet'] : ['training', 'land']).includes(g.kind || 'training'))
  const ownActive = own.filter(g => g.status === 'active')
  const ownClosed = own.filter(g => g.status !== 'active')

  return (
    <section className="bg-pool-800 rounded-xl p-4 space-y-3">
      <div className="flex justify-between items-center gap-2">
        <h3 className="font-semibold text-sm text-accent-400">
          {words.title}{open.length ? <span className="text-pool-500 font-normal"> · {open.length} open</span> : null}
        </h3>
      </div>

      {data === null ? <p className="text-xs text-pool-500">Loading…</p> : (
        <div>
          {open.map(g => <CoachTile key={g.id} goal={g} options={data} busy={busy} act={act} kind={kind} />)}
          {!open.length && !adding && (
            <p className="text-xs text-pool-500 pb-2">
              None yet. {kind === 'racing' ? 'A goal tied to a meet puts a star on their line in the Season Planner; ' : ''}goals print on the athlete plan.
            </p>
          )}
        </div>
      )}

      {data && (adding ? (
        <GoalForm options={data} busy={busy} kind={kind} placeholder={words.placeholder} onCancel={() => setAdding(false)}
          onSave={body => act(() => api.createGoal({ swimmer_id: swimmerId, ...body })).then(ok => ok && setAdding(false))} />
      ) : (
        <button type="button" onClick={() => setAdding(true)} className="desk-btn w-full border-dashed">+ Add a goal</button>
      ))}

      {done.length > 0 && (
        <details>
          <summary className="text-xs text-pool-400 cursor-pointer">Achieved ({done.length})</summary>
          {done.map(g => (
            <div key={g.id} className="flex items-start justify-between gap-2 py-1.5">
              <GoalLine goal={g} />
              <button type="button" disabled={busy} onClick={() => act(() => api.updateGoal(g.id, { achieved: false }))}
                className="text-xs text-pool-400 hover:text-pool-200 shrink-0">Reopen</button>
            </div>
          ))}
        </details>
      )}

      {theirs !== null && (
        <div className="pt-2 border-t border-pool-700 space-y-1">
          <p className="text-xs font-semibold uppercase tracking-wider text-pool-400">{name}&apos;s own · read only</p>
          {ownActive.map(g => <TheirTile key={g.id} goal={g} />)}
          {!ownActive.length && <p className="text-xs text-pool-500">None set on their side.</p>}
          {own.length > 0 && <p className="text-[11px] text-pool-500">You can read these but not change or answer them. Talk about them at a session.</p>}
          {ownClosed.length > 0 && (
            <details>
              <summary className="text-xs text-pool-400 cursor-pointer">Finished with ({ownClosed.length})</summary>
              {ownClosed.map(g => <TheirTile key={g.id} goal={g} />)}
            </details>
          )}
        </div>
      )}
    </section>
  )
}
