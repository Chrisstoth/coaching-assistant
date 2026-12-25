import React, { Suspense, lazy, useState, useEffect } from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { getToken, setToken } from './api'
import { LaneWatchLockup } from './components/LaneWatchBrand'
import UpdateBanner from './components/UpdateBanner'
import './index.css'

function LoginScreen({ onLogin }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      })
      if (!res.ok) {
        setError('Incorrect password')
        setLoading(false)
        return
      }
      const { token } = await res.json()
      setToken(token)
      onLogin()
    } catch {
      setError('Could not reach server')
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 brand-canvas flex flex-col items-center justify-center px-8 gap-10">
      <LaneWatchLockup />
      <form onSubmit={submit} className="w-full max-w-xs space-y-3">
        <input
          type="password"
          autoComplete="current-password"
          placeholder="Password"
          value={password}
          onChange={e => setPassword(e.target.value)}
          className="w-full bg-pool-800 border border-pool-600 rounded-xl px-4 py-3 text-sm text-center focus:outline-none focus:border-accent-500"
        />
        {error && <p className="text-red-400 text-xs text-center">{error}</p>}
        <button
          type="submit"
          disabled={loading || !password}
          className="w-full bg-accent-600 text-on-accent disabled:opacity-50 rounded-xl py-3 text-sm font-semibold"
        >
          {loading ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}

function Root() {
  const [splash, setSplash] = useState(true)
  const [authed, setAuthed] = useState(false)

  useEffect(() => {
    if (getToken() || window.location.hostname === 'localhost') setAuthed(true)
    const t = setTimeout(() => setSplash(false), 1500)
    return () => clearTimeout(t)
  }, [])

  if (splash) {
    return (
      <div className="fixed inset-0 brand-canvas flex items-center justify-center">
        <LaneWatchLockup />
      </div>
    )
  }

  if (!authed) {
    return <LoginScreen onLogin={() => setAuthed(true)} />
  }

  return (
    <BrowserRouter>
      <UpdateBanner />
      <App />
    </BrowserRouter>
  )
}

// The swimmer side (any /me address) is its own app: it never shows the coach's
// sign-in or loads the coach's screens, and keeps its own token.
const SwimmerApp = lazy(() => import('./pages/swimmer/SwimmerApp'))
const swimmerSide = /^\/me(\/|$)/.test(window.location.pathname)
// So is the land coach's: they see only the swimmers who asked for them.
const LandCoachApp = lazy(() => import('./pages/landcoach/LandCoachApp'))
const landCoachSide = /^\/land-coach(\/|$)/.test(window.location.pathname)

function OwnSide({ app: Side }) {
  return (
    <BrowserRouter>
      <UpdateBanner />
      <Suspense fallback={<div className="fixed inset-0 brand-canvas flex items-center justify-center"><LaneWatchLockup /></div>}>
        <Side />
      </Suspense>
    </BrowserRouter>
  )
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {swimmerSide ? <OwnSide app={SwimmerApp} /> : landCoachSide ? <OwnSide app={LandCoachApp} /> : <Root />}
  </React.StrictMode>
)
