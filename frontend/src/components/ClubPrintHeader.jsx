import { useSessionPresentation } from './SessionPresentationProvider'
import { paperColours } from '../clubTheme'

// The club's logo and name at the top of a printed sheet, over a rule in the
// club's colour. Nothing when the club has set neither (the sheet's own title
// still heads it). Sheets are white paper whatever the app's mode: put this
// inside an .lw-paper page.
export default function ClubPrintHeader() {
  const { settings } = useSessionPresentation()
  const { club_name: name, logo_data_url: logo, club_colour: colour } = settings
  if (!name && !logo) return null
  const paper = paperColours(colour)
  return (
    <div className="club-print-head flex items-center gap-3 pb-2 mb-3"
      style={{ borderBottom: `3px solid ${paper.accent}`, '--club-rule': paper.accent, '--club-text': paper.text }}>
      {logo && <img src={logo} alt="" className="h-9 w-auto max-w-[120px] object-contain" />}
      {name && (
        <span className="text-[11px] font-bold uppercase tracking-[0.12em]" style={{ color: paper.text }}>{name}</span>
      )}
    </div>
  )
}

// The screen-only Print button and Back link on a sheet, in the club's colour.
export function usePrintColours() {
  const { settings } = useSessionPresentation()
  const paper = paperColours(settings.club_colour)
  return {
    button: { backgroundColor: paper.accent, color: paper.onAccent },
    link: { color: paper.text },
  }
}
