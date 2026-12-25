import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { sendWords } from '../clubOrganiserLogin'

// On the "Saved" screen: how the same attendance is going to Club Organiser. The register is
// already saved; this just reports the background send, checking for up to a minute.
export default function ClubOrganiserSendLine({ initial, sessionId }) {
  const [send, setSend] = useState(initial)

  useEffect(() => {
    if (!initial || sendWords(initial).done) return undefined
    let stopped = false
    ;(async () => {
      for (let tries = 0; tries < 20 && !stopped; tries += 1) {
        await new Promise(resolve => setTimeout(resolve, 3000))
        if (stopped) return
        try {
          const latest = await api.getClubOrganiserSend(sessionId)
          if (latest && !stopped) {
            setSend(latest)
            if (sendWords(latest).done) return
          }
        } catch {
          return
        }
      }
    })()
    return () => { stopped = true }
  }, [])

  if (!send) return null
  const words = sendWords(send)
  return (
    <p className={`mt-3 rounded-lg bg-pool-900/60 px-3 py-2 text-xs leading-relaxed ${words.needsYou ? 'text-amber-300' : 'text-teal-300'}`}>
      Club Organiser: {words.text}
      {words.needsYou && <> <Link to="/settings/club-organiser" className="underline">Look at it</Link></>}
    </p>
  )
}
