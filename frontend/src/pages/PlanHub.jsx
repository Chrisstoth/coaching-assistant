import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useSessionPresentation } from '../components/SessionPresentationProvider'
import HelpLink from '../components/HelpLink'

const ENERGY_COLOURS = {
  aerobic: 'text-blue-400',
  threshold: 'text-yellow-400',
  speed: 'text-red-400',
  recovery: 'text-green-400',
}

function CalendarIcon() {
  return (
    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="M6.75 3v2.25M17.25 3v2.25M3 18.75V7.5a2.25 2.25 0 0 1 2.25-2.25h13.5A2.25 2.25 0 0 1 21 7.5v11.25m-18 0A2.25 2.25 0 0 0 5.25 21h13.5A2.25 2.25 0 0 0 21 18.75m-18 0v-7.5A2.25 2.25 0 0 1 5.25 9h13.5A2.25 2.25 0 0 1 21 11.25v7.5" />
    </svg>
  )
}

function ListIcon() {
  return (
    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 6.75h12M8.25 12h12m-12 5.25h12M3.75 6.75h.007v.008H3.75V6.75Zm.375 0a.375.375 0 1 1-.75 0 .375.375 0 0 1 .75 0ZM3.75 12h.007v.008H3.75V12Zm.375 0a.375.375 0 1 1-.75 0 .375.375 0 0 1 .75 0Zm-.375 5.25h.007v.008H3.75v-.008Zm.375 0a.375.375 0 1 1-.75 0 .375.375 0 0 1 .75 0Z" />
    </svg>
  )
}

function WriteIcon() {
  return (
    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="m16.862 4.487 1.687-1.688a1.875 1.875 0 1 1 2.652 2.652L10.582 16.07a4.5 4.5 0 0 1-1.897 1.13l-2.685.8.8-2.685a4.5 4.5 0 0 1 1.13-1.897l8.932-8.931ZM19.5 7.125 16.875 4.5M18 13.5V19.125A1.875 1.875 0 0 1 16.125 21H4.875A1.875 1.875 0 0 1 3 19.125V7.875A1.875 1.875 0 0 1 4.875 6H10.5" />
    </svg>
  )
}

function SeasonIcon() {
  return (
    <svg className="w-5 h-5"fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 13.125C3 12.504 3.504 12 4.125 12h2.25c.621 0 1.125.504 1.125 1.125v6.75C7.5 20.496 6.996 21 6.375 21h-2.25A1.125 1.125 0 0 1 3 19.875v-6.75ZM9.75 8.625c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125v11.25c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 0 1-1.125-1.125V8.625ZM16.5 4.125c0-.621.504-1.125 1.125-1.125h2.25C20.496 3 21 3.504 21 4.125v15.75c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 0 1-1.125-1.125V4.125Z" />
    </svg>
  )
}

// One small box per stage a session goes through. Green is done, amber is
// started, and a faint box is not done yet. Register and debrief only count
// once the day has come.
const STAGE_PATHS = {
  written: <path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4" />,
  register: <><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 4h6v3H9zM9 14l2 2 4-4" /></>,
  debrief: <path d="M5 6h14M5 11h14M5 16h9" />,
}

function StageBox({ kind, state, label }) {
  const tone = state === 'done' ? 'bg-teal-600/25 text-teal-300 border-teal-500/50'
    : state === 'part' ? 'bg-amber-500/20 text-amber-300 border-amber-500/50'
    : 'bg-transparent text-pool-600 border-pool-700'
  return (
    <span title={label} aria-label={label} role="img"
      className={`w-6 h-6 rounded-md border grid place-items-center ${tone}`}>
      <svg viewBox="0 0 24 24" className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        {STAGE_PATHS[kind]}
      </svg>
    </span>
  )
}

function stages(session) {
  const today = new Date().toISOString().slice(0, 10)
  const happened = String(session.date) <= today && !['cancelled'].includes(session.status)
  const written = session.plan_ready ? ['done', 'Written and marked ready']
    : session.has_plan ? ['part', 'Written, not marked ready yet'] : ['none', 'No session written']
  const register = session.registered ? ['done', 'Register taken']
    : ['none', happened ? 'Register not taken' : 'Register (not due yet)']
  const debrief = session.debrief_status === 'committed' ? ['done', 'Debrief done']
    : session.debrief_status ? ['part', 'Debrief started, not finished']
    : session.debrief_skipped ? ['none', 'Debrief skipped']
    : ['none', happened ? 'No debrief yet' : 'Debrief (not due yet)']
  return { written, register, debrief }
}

function SessionRow({ session }) {
  const st = stages(session)
  const { energy } = useSessionPresentation()
  const energyDisplay = energy(session.energy_system_focus)
  const eColor = ENERGY_COLOURS[session.energy_system_focus] || 'text-pool-400'
  return (
    <Link
      to={`/sessions/${session.id}`}
      className="flex items-center justify-between py-3 border-b border-pool-700/50 last:border-0"
    >
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <p className="text-sm font-medium text-pool-100 truncate">{session.title || 'Session'}</p>
          {session.cycle_code && <span className="text-[10px] font-semibold text-teal-300">{session.cycle_code}</span>}
        </div>
        <p className="text-xs text-pool-400 mt-0.5">
          {session.date}
          {session.squad && <span className="ml-2 text-pool-500">{session.squad}</span>}
        </p>
      </div>
      <div className="flex items-center gap-2 ml-3 shrink-0">
        <span className="flex items-center gap-1">
          <StageBox kind="written" state={st.written[0]} label={st.written[1]} />
          <StageBox kind="register" state={st.register[0]} label={st.register[1]} />
          <StageBox kind="debrief" state={st.debrief[0]} label={st.debrief[1]} />
        </span>
        {session.energy_system_focus && (
          <span className={`text-xs font-medium ${eColor}`}>
            {energyDisplay.label}
          </span>
        )}
        <svg className="w-4 h-4 text-pool-600" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" d="m8.25 4.5 7.5 7.5-7.5 7.5" />
        </svg>
      </div>
    </Link>
  )
}

export default function PlanHub() {
  const [sessions, setSessions] = useState([])
  const [loadingSessions, setLoadingSessions] = useState(true)

  useEffect(() => {
    api.getSessions({ limit: 8 })
      .then(data => setSessions(Array.isArray(data) ? data.slice(0, 8) : []))
      .catch(() => setSessions([]))
      .finally(() => setLoadingSessions(false))
  }, [])

  return (
    <div className="px-4 pt-4 pb-6 space-y-5 max-w-4xl mx-auto">

      <div className="flex items-center justify-between">
        <h1 className="text-lg font-bold tracking-tight">Plan</h1>
        <HelpLink topic="loop" />
      </div>

      {/* One door for each job */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { to: '/season', icon: <SeasonIcon />, title: 'Season Planner', text: 'Groups, phases, loads and meets' },
          { to: '/builder/new', icon: <WriteIcon />, title: 'Write a session', text: 'With the staff alongside' },
          { to: '/sessions', icon: <ListIcon />, title: 'Sessions', text: 'Past and planned, registers' },
          { to: '/calendar', icon: <CalendarIcon />, title: 'Calendar', text: 'The weekly timetable' },
        ].map(d => (
          <Link key={d.to} to={d.to} className="bg-pool-800 rounded-2xl p-4 flex flex-col gap-2 active:bg-pool-700 transition-colors">
            <span className="p-2 bg-pool-700 rounded-xl text-accent-400 self-start">{d.icon}</span>
            <div>
              <p className="font-medium text-sm text-pool-100">{d.title}</p>
              <p className="text-xs text-pool-400 mt-0.5">{d.text}</p>
            </div>
          </Link>
        ))}
      </div>

      <Link to="/plan/written" className="flex items-center justify-between text-sm text-pool-300 px-1">
        <span>Written sessions: see them all, or move one to the right session</span>
        <span className="text-pool-500">›</span>
      </Link>

      <Link to="/coach-checkins" className="flex items-center justify-between text-sm text-pool-300 px-1">
        <span>Coach check-in: talk through a thought or a change</span>
        <span className="text-pool-500">›</span>
      </Link>

      {/* Recent sessions */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-sm font-semibold text-pool-300 uppercase tracking-wide">Recent Sessions</h2>
          <Link to="/sessions" className="text-xs text-accent-400">See all</Link>
        </div>

        <p className="text-[11px] text-pool-500 mb-2">
          The three boxes are written, register and debrief: green is done, amber is started.
        </p>
        <div className="bg-pool-800 rounded-2xl px-4">
          {loadingSessions ? (
            <div className="py-8 text-center text-pool-500 text-sm">Loading…</div>
          ) : sessions.length === 0 ? (
            <div className="py-8 text-center">
              <p className="text-pool-400 text-sm">No sessions yet</p>
              <Link to="/builder/new" className="text-accent-400 text-sm mt-1 inline-block">Write your first session</Link>
            </div>
          ) : (
            sessions.map(s => <SessionRow key={s.id} session={s} />)
          )}
        </div>
      </div>

    </div>
  )
}
