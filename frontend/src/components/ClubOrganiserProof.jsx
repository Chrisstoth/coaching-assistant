import { useEffect, useState } from 'react'
import { api } from '../api'

// The one-swimmer proof that ticking works from the server. It ticks the chosen
// swimmer on the chosen session, reads the sheet to confirm, unticks, reads again
// to confirm, and leaves the box as it was. Nobody else is touched. This is the
// only thing on this page that writes to Club Organiser.
export default function ClubOrganiserProof({ credentials, sessions }) {
  const [links, setLinks] = useState([])
  const [swimmerId, setSwimmerId] = useState('')
  const [sessionNo, setSessionNo] = useState('')
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.getClubOrganiserLinks().then(r => setLinks(r.links || [])).catch(() => setLinks([]))
  }, [])

  const ready = Boolean(credentials.username.trim() && credentials.password && swimmerId && sessionNo)
  const swimmer = links.find(l => String(l.swimmer_id) === String(swimmerId))
  const session = sessions.find(s => s.session_no === sessionNo)

  const run = async () => {
    if (!ready || running) return
    const ok = window.confirm(
      `This will tick ${swimmer?.swimmer_name} on Club Organiser for ${session?.label}, check it, then untick them and check again.\n\n`
      + 'Nobody else is touched, and it puts the box back as it was.\n\nContinue?',
    )
    if (!ok) return
    setRunning(true)
    setError('')
    setResult(null)
    try {
      setResult(await api.proveClubOrganiserTick({
        username: credentials.username.trim(), password: credentials.password,
        club_no: credentials.clubNo.trim(), section_no: credentials.sectionNo.trim(),
        swimmer_id: Number(swimmerId), session_no: sessionNo,
      }))
    } catch (e) {
      setError(`${e.message} Check ${swimmer?.swimmer_name} on Club Organiser in case the box was left ticked.`)
    }
    setRunning(false)
  }

  const input = 'w-full rounded-lg border border-pool-700 bg-pool-900/30 text-pool-100 text-sm px-3 py-2.5'

  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Prove ticking works</h2>
        <p className="text-xs text-pool-400 mt-1 pl-1 leading-relaxed">
          The one test that writes to Club Organiser. It ticks one swimmer, confirms it by reading the sheet back, unticks them, confirms again, and leaves the box as it was.
        </p>
      </div>

      <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
        {links.length === 0 && <p className="text-xs text-pool-500">Pair at least one swimmer above first.</p>}
        {sessions.length === 0 && <p className="text-xs text-pool-500">Run the check at the top first, so the sessions can be listed.</p>}

        <label className="block">
          <span className="text-xs text-pool-400">Swimmer to test</span>
          <select className={input} value={swimmerId} onChange={e => setSwimmerId(e.target.value)}>
            <option value="">Choose a swimmer</option>
            {links.map(l => <option key={l.swimmer_id} value={l.swimmer_id}>{l.swimmer_name}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="text-xs text-pool-400">Session to test on</span>
          <select className={input} value={sessionNo} onChange={e => setSessionNo(e.target.value)}>
            <option value="">Choose a session</option>
            {sessions.map(s => <option key={s.session_no} value={s.session_no}>{s.label}</option>)}
          </select>
        </label>

        <button type="button" onClick={run} disabled={!ready || running}
          className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2.5">
          {running ? 'Ticking, checking, unticking…' : 'Tick, check, untick'}
        </button>
        {error && <p className="text-sm text-red-300">{error}</p>}
      </div>

      {result && (
        <div className="space-y-3" aria-live="polite">
          <div className="bg-pool-800 border border-pool-700 rounded-xl p-4">
            <p className={`text-sm font-semibold ${result.ok ? 'text-green-400' : 'text-red-300'}`}>
              {result.ok ? 'Ticking works from here' : 'The test did not pass'}
            </p>
            <p className="text-sm text-pool-200 mt-1 leading-relaxed">{result.diagnosis}</p>
            {!result.ok && result.restored === false && (
              <p className="text-sm text-amber-300 mt-2">Please open Club Organiser and check {swimmer?.swimmer_name} on that session.</p>
            )}
          </div>
          <ol className="bg-pool-800 border border-pool-700 rounded-xl divide-y divide-pool-700">
            {result.steps.map(step => (
              <li key={step.step} className="flex items-start gap-3 p-3">
                <span className={`mt-1 w-2.5 h-2.5 shrink-0 ${step.ok ? 'bg-green-500' : 'bg-red-400'}`} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-pool-100">{step.step} <span className="sr-only">{step.ok ? 'worked' : 'failed'}</span></p>
                  <p className="text-xs text-pool-400">{step.detail}</p>
                </div>
                <span className="text-xs text-pool-500 tabular-nums">{(step.ms / 1000).toFixed(1)}s</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}
