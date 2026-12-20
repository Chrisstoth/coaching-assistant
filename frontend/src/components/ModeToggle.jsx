import { useEffect, useState } from 'react'

// The light/dark button, as on the live results site: a moon in light mode (tap for
// dark), a sun in dark mode. index.html owns the rules (window.lwMode): the coach's
// pick is kept on this device, and picking whatever the phone is set to goes back
// to following the phone.
function currentMode() {
  return window.lwMode?.get() || document.documentElement.getAttribute('data-mode') || 'light'
}

export function useMode() {
  const [mode, setMode] = useState(currentMode)
  useEffect(() => {
    const onMode = e => setMode(e.detail || currentMode())
    window.addEventListener('lw:mode', onMode)
    return () => window.removeEventListener('lw:mode', onMode)
  }, [])
  return mode
}

export default function ModeToggle({ className = '' }) {
  const mode = useMode()
  const label = mode === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'
  return (
    <button type="button" onClick={() => window.lwMode?.toggle()} aria-label={label} title={label} className={className}>
      {mode === 'dark' ? (
        <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 3v2.25m6.364.386-1.591 1.591M21 12h-2.25m-.386 6.364-1.591-1.591M12 18.75V21m-4.773-4.227-1.591 1.591M5.25 12H3m4.227-4.773L5.636 5.636M15.75 12a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 0 1 7.5 0Z" />
        </svg>
      ) : (
        <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21.752 15.002A9.72 9.72 0 0 1 18 15.75c-5.385 0-9.75-4.365-9.75-9.75 0-1.33.266-2.597.748-3.752A9.753 9.753 0 0 0 3 11.25C3 16.635 7.365 21 12.75 21a9.753 9.753 0 0 0 9.002-5.998Z" />
        </svg>
      )}
    </button>
  )
}
