// The club's colour, logo and name on the swimmer side, the same as on the coach's
// (Settings, Club name, logo and colour). The coach's picks; nothing to set here.
import { createContext, useContext, useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { LaneWatchWordmark } from '../../components/LaneWatchBrand'
import { applyClubTheme } from '../../clubTheme'
import { getInvite, getSwimmerToken, me } from '../../swimmerApi'

const ClubBrandContext = createContext({})
export const useClubBrand = () => useContext(ClubBrandContext)

const SWIMMER = { brand: me.brand, brandFor: me.brandFor, token: getSwimmerToken, invite: getInvite }

/** `from`: whose sign-in asks for it (the land coach side brings its own). */
export function ClubBrandProvider({ children, from = SWIMMER }) {
  const [club, setClub] = useState({})
  useLocation()                          // signing in or out is a move to another page: look again then
  const token = from.token(), invite = from.invite()
  useEffect(() => {
    if (!token && !invite) return undefined
    let live = true
    // Signed out, the link itself says which club's sign-in page this is
    const ask = token ? from.brand() : from.brandFor(invite)
    ask.then(value => {
      if (!live) return
      setClub(value)
      applyClubTheme(value.club_colour)
    }).catch(() => {})                   // no answer: the colour kept from last time stays on
    return () => { live = false }
  }, [token, invite, from])
  return <ClubBrandContext.Provider value={club}>{children}</ClubBrandContext.Provider>
}

/** The club's logo first when there is one, with LaneWatch beside it, smaller. */
export function ClubMark() {
  const { logo_data_url: logo, club_name: name } = useClubBrand()
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      {logo && (
        <>
          <img src={logo} alt={name || 'Club logo'} className="club-logo h-8 w-auto max-w-[96px] object-contain" />
          <span className="h-6 w-px shrink-0 bg-pool-600" aria-hidden="true" />
        </>
      )}
      <LaneWatchWordmark className={logo ? 'lanewatch-wordmark--small' : ''} />
    </span>
  )
}
