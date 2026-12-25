import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, whenAwake } from '../api'
import ClubOrganiserPairing from '../components/ClubOrganiserPairing'
import ClubOrganiserSlots from '../components/ClubOrganiserSlots'
import ClubOrganiserProof from '../components/ClubOrganiserProof'
import ClubOrganiserConnect from '../components/ClubOrganiserConnect'
import ClubOrganiserSends from '../components/ClubOrganiserSends'
import { canSignIn, loginBody } from '../clubOrganiserLogin'

// Club Organiser: keep the coach's login so a saved register is sent there too, see what was
// sent, and the read-only checks and one-time pairing that make it work.
export default function ClubOrganiserCheck() {
  const [connection, setConnection] = useState(null)
  const loadConnection = async () => {
    try {
      setConnection(await api.getClubOrganiserConnection())
    } catch {
      setConnection({ connected: false })
    }
  }
  useEffect(() => { loadConnection() }, [])
  const connected = Boolean(connection?.connected && connection.status === 'ok')

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [clubNo, setClubNo] = useState('13')
  const [sectionNo, setSectionNo] = useState('07')
  const [sessionNo, setSessionNo] = useState('')
  const [running, setRunning] = useState(false)
  const [waking, setWaking] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  const run = async (event) => {
    event?.preventDefault()
    if (running || !canSignIn({ username, password, clubNo, sectionNo, connected })) return
    setRunning(true)
    setError('')
    setResult(null)
    try {
      const body = loginBody({ username, password, clubNo, sectionNo, connected })
      if (sessionNo) body.session_no = sessionNo
      // Safe to repeat: it only reads.
      setResult(await whenAwake(() => api.checkClubOrganiser(body), { onWaking: () => setWaking(true) }))
    } catch (e) {
      setError(e.message || 'The check could not run.')
    }
    setWaking(false)
    setRunning(false)
  }

  const sheet = result?.sheet
  const input = 'w-full rounded-lg border border-pool-700 bg-pool-900/30 text-pool-100 text-sm px-3 py-2.5'

  return (
    <div className="p-4 space-y-5 pb-8">
      <header className="pt-2">
        <Link to="/settings" className="text-xs text-pool-400">‹ Settings</Link>
        <h1 className="text-xl font-bold tracking-tight mt-1">Club Organiser</h1>
        <p className="text-pool-400 text-sm mt-0.5 leading-relaxed">
          Send each saved register to Club Organiser as well, and the checks that make that work.
        </p>
      </header>

      <ClubOrganiserConnect connection={connection} onChanged={loadConnection} />

      <ClubOrganiserSends connected={connected} />

      <section className="space-y-1">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Check the connection</h2>
        <p className="text-xs text-pool-400 pl-1 leading-relaxed">
          Read-only: signs in and reads an attendance sheet. Nothing is ticked.
          {connected ? ' It uses your saved login.' : ' Without a saved login, the password you type is used once and not kept.'}
        </p>
      </section>

      <form onSubmit={run} className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
        {!connected && (
          <>
            <label className="block">
              <span className="text-xs text-pool-400">Club Organiser username</span>
              <input className={input} value={username} onChange={e => setUsername(e.target.value)}
                autoComplete="off" autoCapitalize="off" spellCheck="false" />
            </label>
            <label className="block">
              <span className="text-xs text-pool-400">Password</span>
              <input className={input} type="password" value={password} onChange={e => setPassword(e.target.value)}
                autoComplete="off" />
            </label>
          </>
        )}

        <details className="text-xs text-pool-400">
          <summary className="cursor-pointer">Squad numbers (leave as they are unless the check says they're wrong)</summary>
          <div className="grid grid-cols-2 gap-3 mt-2">
            <label className="block"><span>Club number</span>
              <input className={input} value={clubNo} onChange={e => setClubNo(e.target.value)} inputMode="numeric" /></label>
            <label className="block"><span>Section number</span>
              <input className={input} value={sectionNo} onChange={e => setSectionNo(e.target.value)} inputMode="numeric" /></label>
          </div>
        </details>

        {result?.sessions?.length > 0 && (
          <label className="block">
            <span className="text-xs text-pool-400">Sheet to open</span>
            <select className={input} value={sessionNo} onChange={e => setSessionNo(e.target.value)}>
              <option value="">Today's, or the next one</option>
              {result.sessions.map(s => <option key={s.session_no} value={s.session_no}>{s.label}</option>)}
            </select>
          </label>
        )}

        <button type="submit" disabled={running || !canSignIn({ username, password, clubNo, sectionNo, connected })}
          className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2.5">
          {running ? (waking ? 'Waking the server…' : 'Checking…') : 'Run the check'}
        </button>
      </form>

      {error && <p className="text-sm text-red-300">{error}</p>}

      {result && (
        <section className="space-y-3" aria-live="polite">
          <div className="bg-pool-800 border border-pool-700 rounded-xl p-4">
            <p className={`text-sm font-semibold ${result.ok ? 'text-green-400' : 'text-red-300'}`}>
              {result.ok ? 'It works from here' : 'It did not get through'}
            </p>
            <p className="text-sm text-pool-200 mt-1 leading-relaxed">{result.diagnosis}</p>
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

          {sheet && (
            <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 text-sm text-pool-200 space-y-1">
              <p className="font-semibold text-pool-100">{sheet.title || sheet.session_label}</p>
              <p>{sheet.swimmers} swimmers on {sheet.pages} page{sheet.pages === 1 ? '' : 's'}, {sheet.ticked} already ticked.</p>
              <p className="text-xs text-pool-400">
                Security token on the sheet: {sheet.has_token ? 'found' : 'not found'}.
                {sheet.swimmers !== sheet.unique_swimmers && ' Some swimmers appeared more than once across the pages.'}
              </p>
            </div>
          )}
        </section>
      )}

      <ClubOrganiserPairing credentials={{ username, password, clubNo, sectionNo, connected }} />

      <ClubOrganiserSlots credentials={{ username, password, clubNo, sectionNo, connected }} />

      <ClubOrganiserProof credentials={{ username, password, clubNo, sectionNo, connected }} sessions={result?.sessions || []} />
    </div>
  )
}
