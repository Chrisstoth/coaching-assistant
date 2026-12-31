import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import HelpLink from '../components/HelpLink'
import { api } from '../api'
import { mountBuilder } from '../notation/builderUi'
import LaneWatchSetSheet from '../components/LaneWatchSetSheet'
import VoiceInput from '../components/VoiceInput'
import GroupSwimmers from '../components/GroupSwimmers'
import RightNow from '../components/RightNow'
import { NoteComposer } from '../components/SessionNotes'
import { queuedSessionNotes } from '../offlineQueue'
import { noteSetOptions, setRefFor } from '../sessionNotes'
import '../notation/builder.css'
import { useLevelWords } from '../components/SessionPresentationProvider'

const toIso = d => d.toISOString().slice(0, 10)
const mondayOf = iso => { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return toIso(d) }

// Who a session was for, in a few words.
function audienceText(payload) {
  const a = payload.audience
  if (a && a.label) return a.label
  if (a && a.kind === 'camp') return 'Camp'
  return payload.squad ? `${payload.squad} squad` : 'Whole squad'
}

/* Who the session was for: the whole squad, one of the plan's groups, a camp, or the
   swimmers picked for it (one on a national or para camp, or the three who still wanted a
   session when the pool shut). The staff only count a session for the swimmers it was for;
   the register confirms who actually swam it. */
// "Ben", "Ben and Sam", "Ben, Sam and Ella", "Ben, Sam and 3 others"
function swimmersLabel(names) {
  if (names.length <= 1) return names[0] || ''
  if (names.length <= 3) return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
  return `${names.slice(0, 2).join(', ')} and ${names.length - 2} others`
}

// Tap each swimmer who is in: a name list, with a find box once the squad is long.
function SwimmerChips({ swimmers, picked, onToggle, field }) {
  const [find, setFind] = useState('')
  const q = find.trim().toLowerCase()
  const listed = swimmers.filter(s => !q || String(s.name || '').toLowerCase().includes(q))
  return (
    <div className="space-y-2">
      {swimmers.length > 12 && <input className={field} value={find} onChange={e => setFind(e.target.value)} placeholder="Find a swimmer…" />}
      <div className="flex gap-1.5 flex-wrap max-h-56 overflow-y-auto" role="group" aria-label="Swimmers">
        {listed.map(s => {
          const on = picked.includes(String(s.id))
          return (
            <button key={s.id} type="button" aria-pressed={on} onClick={() => onToggle(String(s.id))}
              className={`rounded px-2.5 py-1.5 border ${on ? 'bg-accent-600 border-accent-600 text-on-accent font-semibold' : 'bg-pool-700 border-pool-600 text-pool-300'}`}>
              {on ? '✓ ' : ''}{s.name}
            </button>
          )
        })}
        {!listed.length && <span className="text-pool-500">No swimmer matches “{find}”.</span>}
      </div>
    </div>
  )
}

function AudiencePicker({ payload, hasGroups, onSaved, onClose, onWho }) {
  const lw = useLevelWords()
  const a = payload.audience || { kind: 'squad' }
  const [kind, setKind] = useState(a.kind || 'squad')
  const [label, setLabel] = useState(a.label || '')
  const [groupId, setGroupId] = useState((a.training_group_ids || [])[0] || '')
  const [picked, setPicked] = useState(a.kind === 'swimmer' || a.kind === 'camp' ? (a.swimmer_ids || []).map(String) : [])
  const [groups, setGroups] = useState([])
  const [swimmers, setSwimmers] = useState([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.getPlanGroups(payload.session.date, payload.squad).then(setGroups).catch(() => setGroups([]))
    api.getSwimmers().then(list => {
      const live = (list || []).filter(s => s.status !== 'left')
      setSwimmers(live)
      // A name list made from the swimmers isn't the coach's own label: it follows the picks.
      if (a.kind === 'swimmer' && a.label) {
        const names = (a.swimmer_ids || []).map(id => (live.find(s => String(s.id) === String(id)) || {}).name).filter(Boolean)
        if (a.label === swimmersLabel(names) || a.label === names.join(', ')) setLabel('')
      }
    }).catch(() => setSwimmers([]))
  }, [payload.session.date, payload.squad]) // eslint-disable-line react-hooks/exhaustive-deps

  const chosen = picked.map(id => swimmers.find(s => String(s.id) === id)).filter(Boolean)
  const toggle = id => setPicked(p => (p.includes(id) ? p.filter(x => x !== id) : [...p, id]))

  const save = async () => {
    setBusy(true)
    const group = groups.find(g => String(g.training_group_id) === String(groupId))
    const body = { kind, label: null, training_group_ids: [], swimmer_ids: [] }
    if (kind === 'group' && group) Object.assign(body, { label: group.name, training_group_ids: [group.training_group_id], swimmer_ids: group.swimmer_ids })
    if (kind === 'camp') Object.assign(body, { label: label.trim() || 'Camp', swimmer_ids: chosen.map(s => s.id) })
    if (kind === 'swimmer' && chosen.length) Object.assign(body, { label: label.trim() || swimmersLabel(chosen.map(s => s.name)), swimmer_ids: chosen.map(s => s.id) })
    try { const res = await api.setBuilderAudience(payload.id, body); onSaved(res.audience) } finally { setBusy(false) }
  }

  const field = 'w-full bg-pool-700 border border-pool-600 rounded px-2 py-1.5 text-xs text-pool-100'
  return (
    <div className="builder-gut py-3 bg-pool-800 border-b border-pool-700 space-y-2 text-xs">
      <p className="text-pool-400">Who the whole session is for.{hasGroups && <> To say who swims each of its groups, use{' '}
        <button type="button" onClick={onWho} className="text-accent-400 font-semibold">Who swims each group</button>.</>}</p>
      <div className="flex gap-1.5 flex-wrap">
        {[['squad', `Whole ${lw.squad}`], ['group', `One training ${lw.group}`], ['camp', 'A camp or activity'], ['swimmer', 'Select swimmers']].map(([k, t]) => (
          <button key={k} onClick={() => setKind(k)}
            className={`rounded px-3 py-1.5 font-semibold ${kind === k ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-300'}`}>{t}</button>
        ))}
      </div>
      {kind === 'group' && (
        <select className={field} value={groupId} onChange={e => setGroupId(e.target.value)}>
          <option value="">Choose a group…</option>
          {groups.map(g => <option key={g.training_group_id} value={g.training_group_id}>{g.name} ({g.swimmer_ids.length})</option>)}
        </select>
      )}
      {kind === 'swimmer' && (
        <div className="space-y-2">
          <p className="text-pool-300">
            {chosen.length ? <><b className="text-pool-100">{chosen.length} picked:</b> {chosen.map(s => s.name).join(', ')}</> : 'Tap each swimmer the session is for.'}
          </p>
          <p className="text-pool-500">An extra session: they&apos;re marked in on the register, and missing it never counts against anyone&apos;s attendance.</p>
          <SwimmerChips swimmers={swimmers} picked={picked} onToggle={toggle} field={field} />
        </div>
      )}
      {(kind === 'camp' || kind === 'swimmer') && (
        <input className={field} value={label} onChange={e => setLabel(e.target.value)}
          placeholder={kind === 'camp' ? 'Camp or activity, e.g. Lanzarote camp' : 'Optional name, e.g. Pool shut extra or Manchester para camp'} />
      )}
      {kind === 'camp' && (
        <div className="space-y-2">
          <p className="text-pool-300">
            {chosen.length ? <><b className="text-pool-100">{chosen.length} in it:</b> {chosen.map(s => s.name).join(', ')}</> : `Optional: tap anyone from the ${lw.squad} who is in it.`}
          </p>
          <SwimmerChips swimmers={swimmers} picked={picked} onToggle={toggle} field={field} />
        </div>
      )}
      <div className="flex gap-2 justify-end">
        <button onClick={onClose} className="px-3 py-1.5 text-pool-400">Cancel</button>
        <button onClick={save} disabled={busy || (kind === 'group' && !groupId) || (kind === 'swimmer' && !chosen.length)}
          className="px-3 py-1.5 rounded bg-accent-600 text-on-accent font-semibold disabled:opacity-40">Save</button>
      </div>
    </div>
  )
}

/* A session that isn't a timetable slot: who is it for? A squad (each one, once the club has
   more than one), some swimmers (an individual or a few), or a camp or activity that may
   have some of the squad in it. */
function OutsideForm({ busy, onStart, onCancel }) {
  const [squads, setSquads] = useState(null)
  const [swimmers, setSwimmers] = useState([])
  const [choice, setChoice] = useState(null)       // 'squad:<name>' | 'swimmer' | 'camp'
  const [label, setLabel] = useState('')
  const [picked, setPicked] = useState([])

  useEffect(() => {
    let live = true
    Promise.all([api.getPlannerSquads().catch(() => []), api.getSwimmers().catch(() => [])]).then(([planned, list]) => {
      if (!live) return
      const current = (list || []).filter(s => s.status !== 'left')
      setSwimmers(current)
      const names = [...new Set([...(planned || []), ...current.map(s => s.squad)].filter(Boolean))].sort()
      setSquads(names)
      if (names.length < 2) setChoice(c => c || 'squad:')   // one squad: no need to say which
    })
    return () => { live = false }
  }, [])

  const field = 'w-full bg-pool-700 border border-pool-600 rounded px-2 py-1.5 text-xs text-pool-100'
  const options = squads === null ? [] : [
    ...(squads.length >= 2 ? squads.map(n => [`squad:${n}`, `${n} squad`]) : [['squad:', 'The squad']]),
    ['swimmer', 'Select swimmers'],
    ['camp', 'A camp or activity'],
  ]
  const toggle = id => setPicked(p => (p.includes(id) ? p.filter(x => x !== id) : [...p, id]))
  const chosen = picked.map(id => swimmers.find(s => String(s.id) === id)).filter(Boolean)
  const ready = choice && (choice !== 'swimmer' || chosen.length)

  const go = () => {
    if (choice.startsWith('squad:')) return onStart({ squad: choice.slice(6) || null, audience: null })
    const base = { training_group_ids: [], swimmer_ids: chosen.map(s => s.id) }
    if (choice === 'camp') return onStart({ squad: null, audience: { kind: 'camp', label: label.trim() || 'Camp', ...base } })
    onStart({ squad: null, audience: { kind: 'swimmer', label: label.trim() || swimmersLabel(chosen.map(s => s.name)), ...base } })
  }

  return (
    <div className="bg-pool-800 rounded-md px-4 py-3 space-y-3 text-xs">
      <p className="text-sm font-medium text-pool-100">Who is this session for?</p>
      {squads === null && <p className="text-pool-400">Loading…</p>}
      <div className="flex gap-1.5 flex-wrap">
        {options.map(([k, text]) => (
          <button key={k} type="button" onClick={() => setChoice(k)} aria-pressed={choice === k}
            className={`rounded px-3 py-1.5 font-semibold ${choice === k ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-300'}`}>{text}</button>
        ))}
      </div>
      {choice === 'swimmer' && (
        <div className="space-y-2">
          <p className="text-pool-300">{chosen.length ? <><b className="text-pool-100">{chosen.length} picked:</b> {chosen.map(s => s.name).join(', ')}</> : 'Tap one swimmer, or several.'}</p>
          <p className="text-pool-500">An extra session: they&apos;re marked in on the register, and missing it never counts against anyone&apos;s attendance.</p>
          <SwimmerChips swimmers={swimmers} picked={picked} onToggle={toggle} field={field} />
        </div>
      )}
      {choice === 'camp' && (
        <div className="space-y-2">
          <p className="text-pool-500">Training that sits apart from the squad. Name it, and pick anyone from the squad who is in it.</p>
          <p className="text-pool-300">{chosen.length ? <><b className="text-pool-100">{chosen.length} in it:</b> {chosen.map(s => s.name).join(', ')}</> : 'Nobody picked yet (optional).'}</p>
          <SwimmerChips swimmers={swimmers} picked={picked} onToggle={toggle} field={field} />
        </div>
      )}
      {(choice === 'camp' || choice === 'swimmer') && (
        <input className={field} value={label} onChange={e => setLabel(e.target.value)}
          placeholder={choice === 'camp' ? 'Camp or activity, e.g. Lanzarote camp' : 'Optional name, e.g. Pool shut extra'} />
      )}
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} className="px-3 py-1.5 text-pool-400">Cancel</button>
        <button type="button" onClick={go} disabled={busy || !ready}
          className="px-3 py-1.5 rounded bg-accent-600 text-on-accent font-semibold disabled:opacity-40">Start writing</button>
      </div>
    </div>
  )
}

/* Choosing the slot for a new session: a date, then one of that day's timetable sessions. */
function NewSession() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [date, setDate] = useState(params.get('date') || toIso(new Date()))
  const [slots, setSlots] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    setSlots(null)
    api.getCalendar(mondayOf(date))
      .then(days => { if (live) setSlots(((days || []).find(d => d.date === date) || { items: [] }).items.filter(i => i.slot_id)) })
      .catch(() => { if (live) setSlots([]) })
    return () => { live = false }
  }, [date])

  const [outside, setOutside] = useState(false)
  const start = async (slot, who = {}) => {
    setBusy(true); setError('')
    try {
      const res = await api.newBuilderSession({ date, pool_slot_id: slot ? slot.slot_id : null, ...who })
      navigate(`/builder/${res.id}`, { replace: true })
    } catch (e) {
      setError(e.message || 'Could not start the session.')
      setBusy(false)
    }
  }
  // opened from Home for a timetable slot: go straight to that session
  const auto = useRef(false)
  useEffect(() => {
    const slot = Number(params.get('slot'))
    if (slot && !auto.current) { auto.current = true; start({ slot_id: slot }) }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="p-4 space-y-4 max-w-xl mx-auto">
      <div className="flex items-center gap-3">
        <Link to="/plan" className="text-pool-400 text-2xl" aria-label="Back">‹</Link>
        <h1 className="text-lg font-semibold flex-1">Write a session</h1>
        <HelpLink topic="builder" />
      </div>
      <label className="block text-xs text-pool-400">Date
        <input type="date" value={date} onChange={e => setDate(e.target.value)}
          className="mt-1 block w-full bg-pool-700 border border-pool-600 rounded px-3 py-2 text-pool-100" />
      </label>
      <div className="space-y-2">
        <p className="text-xs text-pool-400">Which session?</p>
        {slots === null && <p className="text-sm text-pool-400">Loading the timetable…</p>}
        {slots && slots.map(s => (
          <button key={`${s.slot_id}-${s.session_id ?? 'new'}`} disabled={busy} onClick={() => start(s)}
            className="w-full text-left bg-pool-800 hover:bg-pool-750 rounded-md px-4 py-3 disabled:opacity-50">
            <span className="block text-sm font-medium text-pool-100">{s.label || 'Session'}</span>
            <span className="block text-xs text-pool-400">{s.time}{s.end_time ? `–${s.end_time}` : ''}{s.session_id ? ' · already started, opens it' : ''}</span>
          </button>
        ))}
        {slots && !slots.length && <p className="text-sm text-pool-400">No timetable sessions on this day.</p>}
        {outside
          ? <OutsideForm busy={busy} onStart={who => start(null, who)} onCancel={() => setOutside(false)} />
          : (
            <button disabled={busy} onClick={() => setOutside(true)}
              className="w-full text-left border border-dashed border-pool-600 rounded-md px-4 py-3 text-sm text-pool-300 disabled:opacity-50">
              A session outside the timetable (another squad, swimmers, a camp or activity…)
            </button>
          )}
      </div>
      {error && <p className="text-sm text-red-400">{error}</p>}
      <p className="text-xs text-pool-500">Once it's open, "Draft with Jess" writes it from a brief, and the staff comment as you go.</p>
    </div>
  )
}

// Which view a session opens in: poolside for today's written session on a phone,
// the text view for one with no sets yet, otherwise the plan. ?view=edit, ?view=text
// or ?view=pool always wins.
function openingView(asked, session) {
  if (openInPool(asked, session)) return 'pool'
  if (asked === 'edit' || asked === 'text') return asked
  return (session?.blocks || []).some(b => (b.items || []).length) ? 'edit' : 'text'
}

// On a phone, today's written session opens poolside (big text, screen kept awake);
// Edit is one tap away.
function openInPool(asked, session) {
  if (asked === 'pool') return true
  if (asked === 'edit') return false
  const phone = typeof window !== 'undefined' && window.matchMedia?.('(max-width: 640px)').matches
  const written = (session?.blocks || []).some(b => (b.items || []).length)
  return Boolean(phone && written && session?.date === toIso(new Date()))
}

/* The session before this one, to read alongside while writing. A panel over the side of the
   page: closing it leaves the page, and your place in it, as it was. Read only. */
function LastWeekPanel({ sessionId, onClose }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [pick, setPick] = useState(null)

  useEffect(() => {
    let live = true
    setError('')
    api.getBuilderLastWeek(sessionId, pick).then(d => { if (live) setData(d) }).catch(e => { if (live) setError(e.message || 'Could not open it.') })
    return () => { live = false }
  }, [sessionId, pick])

  const shown = data?.session
  const sheet = shown?.sheet
  const when = iso => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
  return (
    <aside className="fixed right-0 top-12 bottom-0 z-[65] w-full sm:max-w-md bg-pool-900 border-l border-pool-700 shadow-2xl shadow-black/50 flex flex-col"
      role="complementary" aria-label="Last week's session">
      <div className="flex items-center gap-3 px-4 py-3 border-b border-pool-700">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-pool-100">{shown?.week_ago ? 'Last week' : 'Before this one'}</p>
          {shown && <p className="text-xs text-pool-400 truncate">{when(shown.date)}{shown.squad ? ` · ${shown.squad}` : ''}</p>}
        </div>
        {data?.earlier?.length > 1 && (
          <select aria-label="Another earlier session" value={shown?.id || ''} onChange={e => setPick(Number(e.target.value))}
            className="bg-pool-700 border border-pool-600 rounded px-2 py-1 text-xs text-pool-100 max-w-[9rem]">
            {data.earlier.map(s => <option key={s.id} value={s.id}>{when(s.date)}</option>)}
          </select>
        )}
        <button type="button" onClick={onClose} className="text-sm font-semibold text-accent-300 px-2">Close</button>
      </div>
      <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-3 space-y-4">
        {!data && !error && <p className="text-sm text-pool-500">Opening…</p>}
        {error && <p className="text-sm text-red-300">{error}</p>}
        {data && !shown && <p className="text-sm text-pool-400">Nothing written before this session in the same slot yet.</p>}
        {shown && !shown.week_ago && <p className="text-xs text-amber-300">Nothing was written for exactly a week before, so this is the nearest earlier one.</p>}
        {sheet && <h2 className="text-base font-semibold text-pool-100">{sheet.title}</h2>}
        {sheet?.aims.map(aim => <p key={aim} className="text-sm text-pool-300">Aim: {aim}</p>)}
        {sheet?.blocks.map((block, i) => (
          <section key={i}>
            <div className="flex items-baseline gap-2 border-b border-pool-700 pb-1 mb-1.5">
              <h3 className="text-sm font-bold uppercase text-pool-100">{block.name}</h3>
              {block.groups && <span className="text-xs text-accent-300">{block.groups}</span>}
              <span className="ml-auto text-xs text-pool-400 whitespace-nowrap">{block.metres && `${block.metres} m`}{block.time && ` · ${block.time}`}</span>
            </div>
            {block.lines.map((line, j) => <p key={j} className="text-sm leading-6 text-pool-200 whitespace-pre-wrap">{line}</p>)}
          </section>
        ))}
        {sheet && (
          <div className="border-t border-pool-700 pt-2">
            {sheet.totals.map(x => <p key={x.group} className="text-sm font-semibold text-pool-100">{x.group}: {x.metres} m · {x.time}</p>)}
          </div>
        )}
      </div>
    </aside>
  )
}

/* A note made poolside: about the session, or the set that was tapped. */
function PoolNoteSheet({ sessionId, swimmers, setGroups, presetSet, onSaved, onClose }) {
  return (
    <div className="fixed inset-0 z-[60] flex items-end bg-black/55" onClick={onClose}>
      <div className="w-full max-w-lg mx-auto bg-pool-900 border-t border-pool-700 rounded-t-md px-4 pt-4 pb-6 space-y-3 max-h-[88vh] overflow-y-auto"
        onClick={e => e.stopPropagation()} role="dialog" aria-label="Note something">
        <p className="text-sm font-semibold text-pool-100">
          {presetSet?.label ? <>Note about <span className="text-teal-300">{presetSet.label}</span></> : 'Note something'}
        </p>
        <NoteComposer sessionId={sessionId} swimmers={swimmers} setGroups={setGroups} presetSet={presetSet} onSaved={onSaved} onCancel={onClose} />
      </div>
    </div>
  )
}

/* The Session Builder itself, mounted from the builder's own screen code. */
function Builder({ id }) {
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const host = useRef(null)
  const [payload, setPayload] = useState(null)
  const [error, setError] = useState('')
  const [picking, setPicking] = useState(false)
  // who swims each of the session's groups: null, or the group tapped to open it ('' from the toolbar)
  const [who, setWho] = useState(null)
  const [whoNote, setWhoNote] = useState('')
  const [groupCount, setGroupCount] = useState(0)
  const top = useRef(null)
  const openWho = gid => { setPicking(false); setJess(false); setWhoNote(''); setWho(gid || ''); top.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }) }
  // The staff reading along: comments pinned to lines, and Jess drafting from a brief.
  const builderRef = useRef(null)
  const [comments, setComments] = useState([])
  const [loose, setLoose] = useState([])
  const [reading, setReading] = useState(false)
  const [live, setLive] = useState(() => { try { return localStorage.getItem('sb.liveComments') !== 'off' } catch { return true } })
  const [jess, setJess] = useState(false)
  const [brief, setBrief] = useState('')
  const [drafting, setDrafting] = useState('')
  const idle = useRef(null)
  const lastRead = useRef('')
  // Running the session: which view is showing, "ready", and notes made poolside.
  const [view, setView] = useState('edit')
  const [ready, setReady] = useState(false)
  const [readyBusy, setReadyBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [noteFor, setNoteFor] = useState(null)          // null, or { set_ref } while the note sheet is open
  const [noteGroups, setNoteGroups] = useState([])
  const [noteSwimmers, setNoteSwimmers] = useState(null)
  const [lastWeek, setLastWeek] = useState(false)
  const [exportFor, setExportFor] = useState(null)      // null, or { session, blockId, groupId } while sending a set to the stopwatch
  const noted = useRef(new Set())
  const flashTimer = useRef(null)
  const flash = text => { setNotice(text); clearTimeout(flashTimer.current); flashTimer.current = setTimeout(() => setNotice(''), 4000) }
  useEffect(() => () => clearTimeout(flashTimer.current), [])

  const goBack = () => {
    if (location.key !== 'default') navigate(-1)
    else navigate(`/sessions/${id}`, { replace: true })
  }

  // Save what's written first, so the plan that moves is the one on screen.
  const moveIt = async () => {
    try { await builderRef.current?.flush() } catch { /* it stays on screen, marked as not saved */ }
    navigate(`/plan/written?move=${id}`)
  }

  const toggleReady = async () => {
    if (ready && !window.confirm('Mark this session as not ready yet?')) return
    setReadyBusy(true)
    try {
      await builderRef.current?.flush()
      const res = await api.setSessionReady(payload.id, !ready)
      setReady(res.plan_ready)
      flash(res.plan_ready ? 'Marked ready. Home shows it as ready; you can still change it.' : 'No longer marked ready.')
    } catch (e) {
      flash(e.message || 'Could not change that.')
    } finally {
      setReadyBusy(false)
    }
  }

  const openNote = ref => {
    const groups = noteSetOptions(builderRef.current ? builderRef.current.getSession() : payload?.session)
    setNoteGroups(groups)
    setNoteFor({ set_ref: ref ? setRefFor(groups, ref.line_id ? `line:${ref.line_id}` : `block:${ref.block_id}`) : null })
    if (noteSwimmers === null) {
      api.getRegister(payload.id).then(rows => {
        const taken = (rows || []).some(r => r.attended === true || r.attended === false)
        setNoteSwimmers((rows || []).map(r => ({
          id: r.swimmer_id, name: r.swimmer_name || 'Swimmer',
          here: taken ? r.attended === true : Boolean((r.usual_for_slot || r.group_planned != null) && !r.exception_reason),
        })).sort((a, b) => (b.here - a.here) || a.name.localeCompare(b.name)))
      }).catch(() => setNoteSwimmers([]))
    }
  }
  const noteSaved = note => {
    setNoteFor(null)
    const line = note?.set_ref?.line_id
    if (line) { noted.current.add(line); builderRef.current?.setNoted([...noted.current]) }
    const about = [...(note?.swimmer_names || []), note?.set_ref?.label].filter(Boolean).join(' · ')
    flash(note?.pending ? "Noted. It's on this phone and sends when there's signal." : `Noted${about ? `: ${about}` : '.'}`)
  }
  // Poolside, mark the sets already noted this session.
  useEffect(() => {
    if (view !== 'pool' || !payload) return
    let live = true
    api.getSessionNotes(payload.id).catch(() => []).then(saved => {
      if (!live) return
      for (const n of [...(saved || []), ...queuedSessionNotes(payload.id)]) if (n.set_ref?.line_id) noted.current.add(n.set_ref.line_id)
      builderRef.current?.setNoted([...noted.current])
    })
    return () => { live = false }
  }, [view, payload?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const showComments = list => { setComments(list); if (builderRef.current) builderRef.current.setComments(list) }
  const askStaff = async (auto = false) => {
    const b = builderRef.current
    if (!b || reading) return
    const session = b.getSession()
    const key = JSON.stringify(session.blocks) + JSON.stringify(session.groups)
    if (auto && key === lastRead.current) return          // nothing new to read
    lastRead.current = key
    setReading(true)
    try { showComments((await api.reviewBuilderSession(payload.id, session)).comments) }
    catch { /* the staff not answering never blocks writing */ }
    finally { setReading(false) }
  }
  const onChange = () => {
    setGroupCount(builderRef.current ? builderRef.current.groups().length : 0)
    clearTimeout(idle.current)
    if (live) idle.current = setTimeout(() => askStaff(true), 30000)   // after a pause, never on every keystroke
  }
  const onComment = async (c, action) => {
    let body = { action }
    if (action === 'useful' || action === 'notuseful') body = { action: 'useful', useful: action === 'useful' }
    if (action === 'dismiss' && c.flag !== 'safety') {
      const reason = window.prompt(`Why not? ${c.name} won't raise this again on this session either way. Give a reason and they'll remember it for every session.`, '')
      if (reason === null) return
      body.reason = reason
    }
    await api.decideBuilderComment(c.id, body)
    showComments((await api.getBuilderComments(payload.id)).comments)
  }
  const draftWithJess = async () => {
    const b = builderRef.current
    if (!b || !brief.trim()) return
    setDrafting('Jess is writing…')
    try {
      const d = await api.draftBuilderSession(payload.id, b.getSession(), brief)
      b.addBlocks(d.blocks, { title: d.title, aims: d.aims })
      setDrafting([d.note, d.flagged?.length ? `Check these lines: ${d.flagged.join(' · ')}` : ''].filter(Boolean).join(' '))
      setJess(false)
    } catch (e) { setDrafting(e.message || 'Jess could not write it this time.') }
  }
  useEffect(() => () => clearTimeout(idle.current), [])

  useEffect(() => {
    let live = true
    setPayload(null); setError('')
    api.getBuilderSession(id).then(p => { if (live) { setPayload(p); setReady(Boolean(p.plan_ready)) } }).catch(e => { if (live) setError(e.message || 'Could not open the session.') })
    return () => { live = false }
  }, [id])

  useEffect(() => {
    if (!payload || !host.current) return
    const club = payload.club || {}
    const squad = payload.squad || ''
    const builder = mountBuilder(host.current, {
      id: payload.id,
      session: payload.session,
      effSys: payload.effort_scale,
      scales: payload.scales,
      customScales: payload.custom_scales,
      view: openingView(params.get('view'), payload.session),
      pinTop: 48, // the app's fixed header (h-12): poolside group buttons pin below it
      brand: club.name || 'Session Builder',
      logo: club.logo || null,
      pdfAccent: club.colour || null,
      pdfHeader: `${squad ? squad + ' · ' : ''}Session plan`,
      pdfFooter: `${club.name ? club.name + ' ' : ''}Session Builder`,
      save: s => api.saveBuilderSession(payload.id, s),
      onChange: () => onChangeRef.current(),
      onComment: (c, action) => onCommentRef.current(c, action),
      onLooseComments: setLoose,
      onWho: gid => onWhoRef.current(gid),
      // the squad's groups to pick from when adding one (none are added for you)
      planGroups: () => api.getPlanGroups(builderRef.current ? builderRef.current.getSession().date : payload.session.date, squad, payload.id),
      onView: v => setView(v),
      onPoolNote: ref => onPoolNoteRef.current(ref),
      onExportSet: (blockId, groupId) => { const b = builderRef.current; if (b) setExportFor({ session: b.getSession(), blockId, groupId }) },
      onLastWeek: () => setLastWeek(o => !o),
    })
    builderRef.current = builder
    setGroupCount(builder.groups().length)
    api.getBuilderComments(payload.id).then(r => showComments(r.comments)).catch(() => {})
    return () => { builderRef.current = null; builder.destroy() }
    // Mount once per session: later payload changes (e.g. who it's for) must not
    // rebuild the builder from the copy loaded when the page opened.
  }, [payload?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // the builder keeps the first callbacks it was given, so route them through refs
  const onChangeRef = useRef(onChange); onChangeRef.current = onChange
  const onCommentRef = useRef(onComment); onCommentRef.current = onComment
  const onWhoRef = useRef(openWho); onWhoRef.current = openWho
  const onPoolNoteRef = useRef(openNote); onPoolNoteRef.current = openNote
  const toggleLive = () => { const v = !live; setLive(v); try { localStorage.setItem('sb.liveComments', v ? 'on' : 'off') } catch { /* fine */ } }
  const ownAudience = Boolean(payload?.audience && (payload.audience.kind !== 'squad' || payload.audience.label))
  const showFor = ownAudience || !payload?.pool_slot
  const headParts = payload ? [
    showFor ? '' : (payload.squad ? `${payload.squad} squad` : ''),
    payload.cycle_code ? `Week ${payload.cycle_code}` : '',
    payload.pool_slot ? (payload.pool_slot.label || payload.pool_slot.time) : '',
  ].filter(Boolean) : []
  const openCount = comments.filter(c => c.status === 'open').length

  if (error) return <div className="p-4 text-sm text-red-400">{error} <Link className="underline" to="/sessions">Back to sessions</Link></div>
  return (
    <div className={`min-h-full ${lastWeek ? 'lg:pr-[28rem]' : ''}`} ref={top}>
      {payload && (
        <div className="flex items-center justify-between gap-3 builder-gut py-2 bg-pool-900 border-b border-pool-800 text-xs">
          <div className="flex items-center gap-3 min-w-0">
            <button type="button" onClick={goBack} className="text-pool-400 text-xl leading-none" aria-label="Back">‹</button>
            <span className="truncate text-pool-300">
              {/* A session started from a timetable slot already belongs to that slot's squad: say who
                  it is for only when it is something else (a camp, picked swimmers, or off the timetable). */}
              {showFor && <>For <button onClick={() => setPicking(p => !p)} className="min-h-0 min-w-0 font-bold text-pool-100 underline decoration-dotted underline-offset-2">{audienceText(payload)}</button></>}
              {headParts.map((part, i) => <span key={part}>{showFor || i ? ' · ' : ''}{part}</span>)}
            </span>
            {!ownAudience && payload.pool_slot && (
              <button type="button" onClick={() => setPicking(p => !p)} className="min-h-0 min-w-0 shrink-0 text-pool-500 underline decoration-dotted underline-offset-2">Not the usual group?</button>
            )}
          </div>
          <div className="flex items-center gap-3 shrink-0">
            {payload.status !== 'cancelled' && (
              <button type="button" onClick={toggleReady} disabled={readyBusy}
                className={ready ? 'font-semibold text-teal-300 disabled:opacity-50' : 'rounded border border-teal-600/70 px-2.5 py-1 font-semibold text-teal-200 disabled:opacity-50'}
                title={ready ? 'Marked ready. Tap to take that back.' : "Say it's written and ready to run"}>
                {ready ? 'Ready ✓' : 'Mark ready'}
              </button>
            )}
            <Link to={`/sessions/${payload.id}/register`} className="inline-flex items-center text-accent-400 font-semibold">Register</Link>
          </div>
        </div>
      )}
      {payload && notice && (
        <p className="builder-gut py-1.5 bg-teal-950/60 border-b border-teal-800/40 text-xs text-teal-200">{notice}</p>
      )}
      {payload && <RightNow sessionId={payload.id} poolside={view === 'pool'} />}
      {payload && view === 'pool' && (
        <>
          <p className="builder-gut py-1.5 bg-pool-900 border-b border-pool-800 text-xs text-pool-400">Tap a set to note something about it, or use + Note.</p>
          <button type="button" onClick={() => openNote(null)}
            className="fixed bottom-20 right-4 z-40 rounded bg-accent-600 px-5 py-3 text-sm font-semibold text-on-accent shadow-lg shadow-black/40">
            + Note
          </button>
        </>
      )}
      {payload && noteFor && (
        <PoolNoteSheet sessionId={payload.id} swimmers={noteSwimmers || []} setGroups={noteGroups} presetSet={noteFor.set_ref}
          onSaved={noteSaved} onClose={() => setNoteFor(null)} />
      )}
      {payload && lastWeek && <LastWeekPanel sessionId={payload.id} onClose={() => setLastWeek(false)} />}
      {payload && exportFor && (
        <LaneWatchSetSheet session={exportFor.session} blockId={exportFor.blockId} groupId={exportFor.groupId} onClose={() => setExportFor(null)} />
      )}
      {payload && view !== 'pool' && payload.staff_notes?.length > 0 && (
        <details className="builder-gut py-2 bg-pool-900 border-b border-pool-800 text-xs">
          <summary className="cursor-pointer text-pool-300">From the staff since last time ({payload.staff_notes.length})</summary>
          <ul className="mt-1.5 space-y-1">
            {payload.staff_notes.map((n, i) => (
              <li key={i} className="text-pool-300">
                <Link to={`/workbooks/${n.role}/page?path=${encodeURIComponent(n.page)}`} className="font-semibold text-pool-100">{n.name}</Link>{' '}
                <span dangerouslySetInnerHTML={{ __html: n.text.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c])).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>') }} />
              </li>
            ))}
          </ul>
        </details>
      )}
      {payload && view !== 'pool' && (
        <div className="flex items-center gap-2 flex-wrap builder-gut py-2 bg-pool-900 border-b border-pool-800 text-xs">
          <button onClick={() => askStaff(false)} disabled={reading} className="rounded border border-pool-700 bg-pool-800 px-3 py-1.5 font-semibold text-pool-100 disabled:opacity-50">
            {reading ? 'The staff are reading…' : 'Ask the staff'}
          </button>
          <button onClick={() => setJess(j => !j)} className="rounded border border-pool-700 bg-pool-800 px-3 py-1.5 font-semibold text-pool-100">Draft with Jess</button>
          {groupCount > 0 && (
            <button onClick={() => (who === null ? openWho('') : setWho(null))} className="rounded border border-pool-700 bg-pool-800 px-3 py-1.5 font-semibold text-pool-100">Who swims each group</button>
          )}
          <button type="button" onClick={moveIt} title="Put this plan on a different timetable session" className="rounded border border-pool-700 bg-pool-800 px-3 py-1.5 font-semibold text-pool-100">Move</button>
          <label className="flex items-center gap-1.5 text-pool-400 ml-auto">
            <input type="checkbox" checked={live} onChange={toggleLive} /> Comment as I write
          </label>
          {openCount > 0 && <span className="w-full text-pool-400">{openCount} comment{openCount === 1 ? '' : 's'} from the staff, under the sets they're about.</span>}
          {loose.map(c => (
            <span key={c.id} className="w-full text-pool-300"><b className={c.flag === 'safety' ? 'text-red-400' : 'text-pool-100'}>{c.name}{c.flag === 'safety' ? ' · safety' : ''}</b> {c.message}{' '}
              <button onClick={() => onComment(c, 'accept')} className="text-accent-400">Accept</button>{' · '}
              <button onClick={() => onComment(c, 'dismiss')} className="text-pool-400">{c.flag === 'safety' ? 'Acknowledge' : 'Dismiss'}</button></span>
          ))}
          {drafting && !jess && <span className="w-full text-pool-300">Jess: {drafting}</span>}
          {whoNote && who === null && <span className="w-full text-teal-300">{whoNote}</span>}
        </div>
      )}
      {payload && jess && (
        <div className="builder-gut py-3 bg-pool-800 border-b border-pool-700 space-y-2 text-xs">
          <p className="text-pool-300">Tell Jess what the session is for: the aim, the groups, anything you want in it. She writes it in your current style; you edit from there.</p>
          <textarea value={brief} onChange={e => setBrief(e.target.value)} rows={3} placeholder="e.g. Aerobic Monday. Girls threshold 3 rounds, boys pull with paddles, finish with some fast 25s off the blocks."
            className="w-full bg-pool-700 border border-pool-600 rounded px-3 py-2 text-sm text-pool-100" />
          <VoiceInput onTranscript={t => setBrief(b => (b ? b + ' ' : '') + t)} placeholder="Or tap the mic and say it" />
          <div className="flex gap-2 justify-end">
            <button onClick={() => setJess(false)} className="px-3 py-1.5 text-pool-400">Cancel</button>
            <button onClick={draftWithJess} disabled={!brief.trim() || drafting === 'Jess is writing…'}
              className="px-3 py-1.5 rounded bg-accent-600 text-on-accent font-semibold disabled:opacity-40">{drafting === 'Jess is writing…' ? 'Jess is writing…' : 'Write it'}</button>
          </div>
        </div>
      )}
      {payload && picking && (
        <AudiencePicker payload={payload} hasGroups={groupCount > 0} onWho={() => openWho('')} onClose={() => setPicking(false)}
          onSaved={audience => { setPicking(false); setPayload(p => ({ ...p, audience })) }} />
      )}
      {payload && who !== null && builderRef.current && (
        <GroupSwimmers builder={builderRef.current} sessionId={payload.id} focusGroup={who}
          onClose={() => setWho(null)}
          onSaved={res => {
            setWho(null)
            setWhoNote(res.register_moved
              ? `Saved. ${res.register_moved} swimmer${res.register_moved === 1 ? '' : 's'} moved into their group on the register.`
              : 'Saved who swims each group.')
          }} />
      )}
      {!payload && <p className="p-4 text-sm text-pool-400">Opening the session…</p>}
      <div ref={host} />
    </div>
  )
}

export default function SessionBuilder() {
  const { id } = useParams()
  return id === 'new' || !id ? <NewSession /> : <Builder id={id} />
}
