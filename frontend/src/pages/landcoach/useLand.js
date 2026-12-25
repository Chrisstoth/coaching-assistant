import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'

/** Loads a screen's data; sends them to sign in, or to the terms, when the server says so.
 * An error clears what was on screen: a swimmer who has stopped them is gone at once. */
export default function useLand(load, deps = []) {
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const run = useCallback(() => {
    setError('')
    return load().then(setData).catch(err => {
      if (err.status === 401) navigate('/land-coach/sign-in', { replace: true })
      else if (err.status === 403 && err.message === 'terms') navigate('/land-coach/terms', { replace: true })
      else { setData(null); setError(err.message) }
    })
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { run() }, [run])
  return { data, error, reload: run }
}
