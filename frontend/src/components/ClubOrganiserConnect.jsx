import { useState } from 'react'
import { api } from '../api'

// Keep the coach's Club Organiser login on the server, so saving a register here can send it
// to Club Organiser too. The password is checked with a real sign-in before it is kept, is
// stored encrypted, and is never sent back to this screen.
export default function ClubOrganiserConnect({ connection, onChanged }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const input = 'w-full rounded-lg border border-pool-700 bg-pool-900/30 text-pool-100 text-sm px-3 py-2.5'

  const connect = async (event) => {
    event.preventDefault()
    if (busy || !username.trim() || !password) return
    setBusy(true)
    setError('')
    try {
      await api.connectClubOrganiser({ username: username.trim(), password })
      setPassword('')
      await onChanged()
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  const disconnect = async () => {
    if (!window.confirm('Forget your Club Organiser login? Registers will stop being sent there until you connect again.')) return
    setBusy(true)
    try {
      await api.disconnectClubOrganiser()
      await onChanged()
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  if (connection === null) return <p className="text-xs text-pool-500">Reading the connection…</p>

  const connected = connection.connected
  const refused = connected && connection.status === 'refused'

  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-xs font-semibold uppercase tracking-wider text-pool-500 pl-1">Connect Club Organiser</h2>
        <p className="text-xs text-pool-400 mt-1 pl-1 leading-relaxed">
          Keep your login here, and every register you save is sent to Club Organiser as well.
        </p>
      </div>

      <div className="bg-pool-800 border border-pool-700 rounded-xl p-4 space-y-3">
        {connected && !refused && (
          <>
            <p className="text-sm text-green-400 font-semibold">Connected as {connection.username}</p>
            <p className="text-xs text-pool-400 leading-relaxed">
              Saving a register sends the same attendance to Club Organiser. Your password is kept encrypted on the server and never shown again.
            </p>
            <button type="button" onClick={disconnect} disabled={busy}
              className="w-full rounded-lg bg-pool-700 hover:bg-pool-600 disabled:opacity-50 text-pool-100 text-sm font-semibold px-4 py-2.5">
              Disconnect and forget my login
            </button>
          </>
        )}

        {(!connected || refused) && (
          <form onSubmit={connect} className="space-y-3">
            {refused && (
              <p className="text-sm text-red-300 leading-relaxed">
                Club Organiser refused the saved login, so nothing is being sent. If you changed your password there, enter the new one here.
              </p>
            )}
            <label className="block">
              <span className="text-xs text-pool-400">Club Organiser username</span>
              <input className={input} value={username} onChange={e => setUsername(e.target.value)}
                autoComplete="off" autoCapitalize="off" spellCheck="false" />
            </label>
            <label className="block">
              <span className="text-xs text-pool-400">Password</span>
              <input className={input} type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="off" />
            </label>
            <button type="submit" disabled={busy || !username.trim() || !password}
              className="w-full rounded-lg bg-accent-600 hover:bg-accent-500 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2.5">
              {busy ? 'Signing in to check…' : 'Check it works and keep it'}
            </button>
            <p className="text-xs text-pool-500 leading-relaxed">
              It signs in once to check the login is right, and keeps it only if that works. Stored encrypted; disconnect any time.
            </p>
          </form>
        )}
        {error && <p className="text-sm text-red-300">{error}</p>}
      </div>
    </section>
  )
}
