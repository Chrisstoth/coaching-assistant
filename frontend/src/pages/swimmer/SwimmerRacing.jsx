import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import MeetCalendar, { EntriesByDay, PRIORITY, meetDates } from '../../components/MeetCalendar'
import Tick from '../../components/Tick'
import TickDropdown from '../../components/TickDropdown'
import { isPreview, me } from '../../swimmerApi'
import { dateRange, dayLabel, formatTime } from '../../swimmerView'
import { CoachGoals, GoalsBoard } from './SwimmerGoals'
import { MEET_RATINGS, SWIM_RATINGS, ratingsText, setRatings as onlySet } from './ratings'
import { Card, Loading, PageHead, RatingSlider, SubTabs, useMine } from './ui'

// Racing has three pages: the galas (which they'll be at, how much each matters,
// what they'll swim, and the chart), their racing goals, and their gala and race
// reviews.
const TABS = [
  ['/me/racing', 'Galas', true],
  ['/me/racing/goals', 'Goals'],
  ['/me/racing/reviews', 'Reviews'],
]

function Head({ title }) {
  return (
    <>
      <PageHead kicker="Racing" title={title} />
      <SubTabs tabs={TABS} />
    </>
  )
}

// Every individual event, for a gala whose timetable isn't in yet.
const STANDARD_EVENTS = [
  ...[50, 100, 200, 400, 800, 1500].map(d => `${d} Freestyle`),
  ...['Backstroke', 'Breaststroke', 'Butterfly'].flatMap(s => [50, 100, 200].map(d => `${d} ${s}`)),
  '100 IM', '200 IM', '400 IM',
]

/** The galas: the chart of what's coming, then every gala to tick off. */
export default function SwimmerRacing() {
  const { data: cal, error, setData, reload } = useMine(() => me.meets())
  const { data: home } = useMine(() => me.home())
  const save = async (meet, plan) => {
    // Show the tick at once, then take the server's word for it
    setData(d => ({ ...d, meets: d.meets.map(m => (m.id === meet.id ? { ...m, my_plan: plan, my_target: Boolean(plan?.going) || m.my_target } : m)) }))
    try {
      await me.setMeetPlan(meet.id, plan || { going: false })
    } finally {
      reload()
    }
  }
  return (
    <>
      <Head title="Galas" />
      {!cal ? <Loading error={error} /> : (
        <>
          <Card><MeetCalendar meets={cal.meets} listless /></Card>
          <MyGalas meets={cal.meets} onSave={save} />
        </>
      )}
      {home?.last_meet && <LastMeet last={home.last_meet} />}
    </>
  )
}

/** Every gala coming up: tick the ones they'll be at, then a priority and their events. */
function MyGalas({ meets, onSave }) {
  const preview = isPreview()
  const [failed, setFailed] = useState('')
  const change = async (m, next) => {
    setFailed('')
    const plan = next.going || next.priority || next.events?.length
      ? { going: Boolean(next.going), priority: next.priority || null, events: next.events || [] }
      : null
    try { await onSave(m, plan) } catch (err) { setFailed(err.message) }
  }
  if (!meets.length) return <Card title="Galas"><p className="text-sm text-pool-400">No galas on the calendar in the next six months.</p></Card>
  return (
    <Card title="Galas coming up" aside="Tick the ones you'll be at">
      <p className="text-xs text-pool-400">Your coach can see what you pick here, but only you can change it.</p>
      {failed && <p className="text-sm text-red-400">{failed}</p>}
      <div className="divide-y divide-pool-700">
        {meets.map(m => {
          const plan = m.my_plan || { going: false, priority: null, events: [] }
          const events = (m.programme?.length ? m.programme : STANDARD_EVENTS).map(e => [e, e])
          for (const e of plan.events) if (!events.some(([k]) => k === e)) events.push([e, e])
          return (
            <div key={m.id} className="py-3 space-y-2">
              <div className="flex items-start gap-3">
                <span className="pt-0.5">
                  <Tick on={plan.going} disabled={preview} label={plan.going ? "I'll be there: tap to untick" : "Tick if you'll be there"}
                    onClick={() => change(m, { ...plan, going: !plan.going })} />
                </span>
                <span className="flex-1 min-w-0">
                  <span className="block text-sm font-semibold text-pool-100">{m.name}</span>
                  <span className="block text-xs text-pool-400">
                    {[meetDates(m), m.course, m.location, m.days_away > 0 ? `in ${m.days_away} days` : 'on now'].filter(Boolean).join(' · ')}
                  </span>
                  {m.entered && <span className="block text-xs text-emerald-400">Your coach has entered you in {m.entries.length} event{m.entries.length === 1 ? '' : 's'}</span>}
                </span>
                <select value={plan.priority || ''} disabled={preview} aria-label={`How much ${m.name} matters`}
                  onChange={e => change(m, { ...plan, going: true, priority: e.target.value || null })}
                  className="shrink-0 bg-pool-800 border border-pool-600 rounded-md px-2 py-1.5 text-sm font-bold"
                  style={{ color: plan.priority ? PRIORITY[plan.priority].hex : undefined }}>
                  <option value="">Priority</option>
                  {['A', 'B', 'C'].map(p => <option key={p} value={p}>{PRIORITY[p].words}</option>)}
                </select>
              </div>
              {plan.going && (
                <div className="pl-8 space-y-2">
                  <TickDropdown label="My events" options={events} value={plan.events} disabled={preview}
                    empty={m.programme?.length ? 'Pick from the programme' : 'Pick your events'}
                    onChange={list => change(m, { ...plan, events: list })} />
                  {m.entered && (
                    <details>
                      <summary className="text-xs text-pool-400 cursor-pointer">What your coach entered you in</summary>
                      <div className="pt-2"><EntriesByDay entries={m.entries} /></div>
                    </details>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>
      <p className="text-xs text-pool-400">This is your own list, for you. Your coach does the entries: talk to them at a session about any gala you want to swim.</p>
    </Card>
  )
}

/** Their racing goals, and the coach's goals for them. */
export function RacingGoals() {
  const { data, error, reload } = useMine(() => me.goals())
  return (
    <>
      <Head title="Racing goals" />
      {!data ? <Loading error={error} /> : (
        <>
          <GoalsBoard goals={data.own_goals.filter(g => g.kind === 'racing' || g.kind === 'meet')} kind="racing"
            title="My racing goals" onChanged={reload} placeholder="e.g. 100 Free under 58.5 SC by the Winter Open" />
          <CoachGoals goals={data.coach_goals.filter(g => g.kind === 'racing')} />
        </>
      )}
    </>
  )
}

/** The latest gala, with a way into its review. */
export function LastMeet({ last }) {
  return (
    <Card title="Last meet" aside={`${last.name} · ${dateRange(last.date, last.date_to)}`}>
      <div className="space-y-2">
        {last.swims.map(s => (
          <div key={s.id} className="grid grid-cols-[minmax(0,1fr)_64px_40px] gap-2 items-center text-sm">
            <span className="text-pool-200 truncate">{s.event_name || s.event}{s.round ? ` · ${s.round}` : ''}</span>
            <strong className="text-right tabular-nums text-pool-100">{formatTime(s.time_seconds)}</strong>
            {s.pb === true
              ? <span className="text-[10px] font-extrabold text-center text-white bg-emerald-700 py-0.5">PB</span>
              : s.vs_best != null
                ? <span className="text-xs text-center text-pool-400">+{s.vs_best.toFixed(2)}</span>
                : <span />}
          </div>
        ))}
      </div>
      <Link to={`/me/racing/reviews${last.id ? `?meet=${last.id}` : ''}`} className="desk-btn desk-btn--sm w-full">Review this gala</Link>
    </Card>
  )
}

// ---------------------------------------------------------------- reviews

/** The galas they've swum, from their times: by gala where the swim is linked to one. */
function galasFrom(times) {
  const out = []
  for (const t of times || []) {
    const key = t.meet_id ? `meet:${t.meet_id}` : `other:${t.meet || 'Other swims'}|${(t.date || '').slice(0, 7)}`
    let g = out.find(x => x.key === key)
    if (!g) out.push(g = { key, meetId: t.meet_id || null, name: t.meet || 'Other swims', date: t.date, swims: [] })
    g.swims.push(t)
    if (t.date && (!g.date || t.date > g.date)) g.date = t.date
  }
  return out.sort((a, b) => (b.date || '').localeCompare(a.date || ''))
}

/** Pick a gala, rate it, then pick the races to rate one by one. */
export function RacingReviews() {
  const [params, setParams] = useSearchParams()
  const { data, error } = useMine(() => me.times())
  const [reviews, setReviews] = useState({})
  const galas = useMemo(() => galasFrom(data?.times), [data])
  const swimId = Number(params.get('swim')) || null
  const wanted = params.get('meet') ? `meet:${params.get('meet')}` : galas.find(g => g.swims.some(t => t.id === swimId))?.key
  const [key, setKey] = useState(null)
  const [picked, setPicked] = useState(() => new Set(params.get('swim') ? [Number(params.get('swim'))] : []))

  const loadReviews = () => Promise.all([me.notes({ kind: 'meet' }), me.notes({ kind: 'swim' })])
    .then(([a, b]) => {
      const out = {}
      for (const n of [...b.notes, ...a.notes].reverse()) if (Object.keys(n.ratings || {}).length) out[n.key] = n
      setReviews(out)
    }).catch(() => {})
  useEffect(() => { loadReviews() }, [])
  useEffect(() => {
    if (!galas.length) return
    if (!key || !galas.some(g => g.key === key)) setKey(galas.find(g => g.key === wanted)?.key || galas[0].key)
  }, [galas]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return <><Head title="Reviews" /><Loading error={error} /></>
  const gala = galas.find(g => g.key === key)
  const pickGala = k => {
    setKey(k)
    setPicked(new Set())
    const g = galas.find(x => x.key === k)
    setParams(g?.meetId ? { meet: String(g.meetId) } : {}, { replace: true })
  }
  const flip = id => setPicked(prev => {
    const next = new Set(prev)
    next.has(id) ? next.delete(id) : next.add(id)
    return next
  })

  return (
    <>
      <Head title="Gala and race reviews" />
      {!galas.length ? <Card><p className="text-sm text-pool-400">Once you&apos;ve raced, your galas show here to review.</p></Card> : (
        <>
          <select value={key || ''} onChange={e => pickGala(e.target.value)} aria-label="Which gala"
            className="w-full bg-pool-800 border border-pool-600 rounded-md px-3 py-2.5 text-sm text-pool-100">
            {galas.map(g => (
              <option key={g.key} value={g.key}>
                {g.name}{g.date ? ` · ${dayLabel(g.date, { day: 'numeric', month: 'short', year: 'numeric' })}` : ''}{g.meetId && reviews[`meet:${g.meetId}`] ? ' ✓' : ''}
              </option>
            ))}
          </select>

          {gala?.meetId && (
            <Review key={`meet:${gala.meetId}`} title="The gala" kind="meet" refObj={{ meet_id: gala.meetId }} list={MEET_RATINGS}
              existing={reviews[`meet:${gala.meetId}`]} onSaved={loadReviews} placeholder="How the gala went for you overall (optional)" />
          )}

          {gala && (
            <Card title="Pick the races to rate" aside={`${gala.swims.length} race${gala.swims.length === 1 ? '' : 's'}`}>
              <div className="divide-y divide-pool-700">
                {gala.swims.map(t => {
                  const done = reviews[`swim:${t.id}`]
                  return (
                    <div key={t.id} className="flex items-center gap-3 py-2.5">
                      <Tick on={picked.has(t.id)} onClick={() => flip(t.id)} label={`Rate ${t.event_name || t.event}`} />
                      <button type="button" onClick={() => flip(t.id)} className="flex-1 min-w-0 text-left">
                        <span className="block text-sm font-semibold text-pool-100 truncate">{t.event_name || t.event}{t.round ? <span className="text-pool-400 font-normal"> · {t.round}</span> : null}</span>
                        <span className="block text-xs text-pool-400">{done ? `Rated · ${ratingsText(done.ratings, SWIM_RATINGS)}` : 'Not rated yet'}</span>
                      </button>
                      <span className="text-sm font-bold tabular-nums text-pool-100">{formatTime(t.time_seconds)}</span>
                    </div>
                  )
                })}
              </div>
            </Card>
          )}

          {gala?.swims.filter(t => picked.has(t.id)).map(t => (
            <Review key={`swim:${t.id}`} title={`${t.event_name || t.event}${t.round ? ` · ${t.round}` : ''} · ${formatTime(t.time_seconds)}`}
              kind="swim" refObj={{ swim_id: t.id }} list={SWIM_RATINGS} existing={reviews[`swim:${t.id}`]} onSaved={loadReviews}
              placeholder="What went well, what you'd change (optional)" onClose={() => flip(t.id)} />
          ))}
        </>
      )}
      <p className="px-1 text-xs text-pool-400">Ratings start blank: only the ones you set are saved. Your coach sees them only if you share your notes with them.</p>
    </>
  )
}

/** One review: the ratings (drag each arrow, 1 to 5), a few words, save. Saving
 * again replaces the last review of the same thing. */
function Review({ title, kind, refObj, list, existing, onSaved, placeholder, onClose }) {
  const preview = isPreview()
  const [values, setValues] = useState(existing?.ratings || {})
  const [text, setText] = useState(existing?.text || '')
  const [justMe, setJustMe] = useState(Boolean(existing?.private))
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  useEffect(() => {
    setValues(existing?.ratings || {})
    setText(existing?.text || '')
    setJustMe(Boolean(existing?.private))
  }, [existing?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const ratings = onlySet(values)
  const save = async () => {
    setBusy(true)
    setMessage(null)
    try {
      const r = await me.addNote({ kind, ref: refObj, review: true, ratings, text: text.trim() || null, private: justMe })
      setMessage(r.held_because?.length
        ? ['amber', `Saved, but held back because it has ${r.held_because.join(', ')}. It stays here and never reaches your coach.`]
        : ['ok', 'Saved.'])
      onSaved?.()
    } catch (err) { setMessage(['red', err.message]) } finally { setBusy(false) }
  }
  return (
    <Card title={title} aside={onClose ? <button type="button" onClick={onClose} className="underline">Close</button> : existing ? 'Rated' : null}>
      <div className="space-y-3">
        {list.map(([key, label, hint]) => (
          <RatingSlider key={key} label={label} hint={hint} value={values[key] ?? null} disabled={preview}
            onChange={v => setValues(r => ({ ...r, [key]: v }))} />
        ))}
      </div>
      <textarea value={text} onChange={e => setText(e.target.value)} maxLength={500} rows={3} aria-label="Notes" disabled={preview}
        placeholder={placeholder} className="w-full bg-pool-800 border border-pool-600 rounded-md p-2.5 text-sm text-pool-100 resize-none" />
      <label className="flex items-center gap-2 text-sm text-pool-300">
        <input type="checkbox" checked={justMe} onChange={e => setJustMe(e.target.checked)} disabled={preview} className="w-4 h-4" />
        Just for me
      </label>
      {!preview && (
        <button type="button" onClick={save} disabled={busy || (!Object.keys(ratings).length && !text.trim())} className="desk-btn desk-btn--primary w-full">
          {busy ? 'Saving…' : existing ? 'Save changes' : 'Save'}
        </button>
      )}
      {message && <p className={`text-sm ${message[0] === 'ok' ? 'text-emerald-400' : message[0] === 'red' ? 'text-red-400' : 'text-amber-400'}`}>{message[1]}</p>}
    </Card>
  )
}
