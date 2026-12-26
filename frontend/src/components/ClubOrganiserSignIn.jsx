import { useState } from 'react'
import { api } from '../api'

// Signing in to Club Organiser once: the login is checked with a real sign-in, then kept
// encrypted on the server. In Settings, and on the register when an import needs it.
export default function ClubOrganiserSignIn({ onDone, label = 'Sign in and keep it' }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const input = 'w-full rounded-lg border border-pool-700 bg-pool-900/30 text-pool-100 text-base px-3 py-2.5'

  const connect = async event => {
    event.preventDefault()
    if (busy || !username.trim() || !password) return
    setBusy(true)
    setError('')
    try {
      await api.connectClubOrganiser({ username: username.trim(), password })
    } catch (e) {
      setError(e.message)
      setBusy(false)
      return
    }
    setPassword('')
    setBusy(false)
    await onDone()
  }

  return (
    <form onSubmit={connect} className="space-y-3">
      <label className="block">
        <span className="text-xs text-pool-400">Club Organiser username</span>
        <input className={input} value={username} onChange={e => setUsername(e.target.value)}
          autoComplete="off" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
      </label>
      <label className="block">
        <span className="text-xs text-pool-400">Password</span>
        <input className={input} type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="off" />
      </label>
      {error && <p className="text-sm text-red-300" role="alert">{error}</p>}
      <button type="submit" disabled={busy || !username.trim() || !password}
        className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-on-accent text-sm font-semibold px-4 py-2.5">
        {busy ? 'Signing in…' : label}
      </button>
      <p className="text-xs text-pool-400 leading-relaxed">
        You only do this once. It&apos;s kept encrypted on the server, not on this phone, and registers you save are sent to Club Organiser too. Disconnect any time in Settings.
      </p>
    </form>
  )
}
