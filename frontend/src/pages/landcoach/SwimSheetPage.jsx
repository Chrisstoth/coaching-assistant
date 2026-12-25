import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { land } from '../../landCoachApi'
import { buildSessionPrintHtml, normalisePresentation } from '../../sessionPresentation'
import { dayLabel, sheetFor } from '../../swimmerView'
import { Loading, PageHead } from '../swimmer/ui'
import useLand from './useLand'

const PLAIN = '<style>.screen-actions{display:none}body{width:auto;min-height:0;margin:0;padding:12px}</style></head>'

/** What they swam or will swim, as the swimmer sees it: their group's sheet, read-only. */
export default function SwimSheetPage() {
  const { id, swimId } = useParams()
  const navigate = useNavigate()
  const { data, error } = useLand(() => land.swim(id, swimId), [id, swimId])
  const [height, setHeight] = useState(600)
  const html = useMemo(() => data && buildSessionPrintHtml({
    session: sheetFor(data.session, data.session.my_group), settings: normalisePresentation(data.style), autoPrint: false,
  }).replace('</head>', PLAIN), [data])
  const fit = e => {
    const frame = e.target
    const measure = () => {
      const body = frame.contentDocument?.body
      if (body) setHeight(body.scrollHeight + 8)
    }
    measure()
    setTimeout(measure, 400)   // again once the sheet's fonts are in
  }
  return (
    <>
      <button type="button" onClick={() => navigate(-1)} className="px-1 text-left text-sm font-bold text-accent-400">‹ Back</button>
      {data ? (
        <>
          <PageHead kicker={[dayLabel(data.session.date), data.session.start_time].filter(Boolean).join(' · ')} title={data.session.title || 'Swim'} />
          <iframe title="Session sheet" srcDoc={html} onLoad={fit} className="w-full border border-pool-700 bg-white" style={{ height }} />
        </>
      ) : <Loading error={error} />}
    </>
  )
}
