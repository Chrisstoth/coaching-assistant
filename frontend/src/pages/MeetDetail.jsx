import { useEffect, useState } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { SWIM_EVENTS } from '../swimEvents'
import { slimPastedHtml } from '../pastedPage'
import AskTheStaff from '../components/AskTheStaff'
import { LaneWatchMark } from '../components/LaneWatchBrand'
import { EntryRuleChip, EntryRulePicker } from '../components/MeetEntryRule'

const ROUND_LABELS = { H: 'heat', F: 'final', S: 'semi', A: 'A final', B: 'B final' }
const LEVEL_LABELS = { club: 'Club', county: 'County', regional: 'Regional', national: 'National', international: 'International' }

const PRIORITY_COLORS = {
  A: 'bg-emerald-800 text-emerald-200',
  B: 'bg-blue-900 text-blue-200',
  C: 'bg-pool-700 text-pool-300',
}


function fmtDateRange(d1, d2) {
  if (!d1) return ''
  const fmt = (d) => new Date(d + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
  if (!d2 || d1 === d2) return fmt(d1)
  const a = new Date(d1 + 'T00:00:00'), b = new Date(d2 + 'T00:00:00')
  if (a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth())
    return `${a.getDate()}–${b.getDate()} ${a.toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })}`
  return `${a.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })} – ${fmt(d2)}`
}

// A gala raced over separate weekends: which weekend a day falls in.
function partOf(meet, iso) {
  const parts = meet?.parts || []
  if (parts.length < 2 || !iso) return null
  return parts.find(p => p.first <= iso && iso <= p.last) || null
}

// "W2" for a chip; the full label goes in its title.
const shortPart = label => (label || '').replace(/^Weekend\s*/, 'W').replace(/^Part\s*/, 'P')

function QualificationPanel({ meetId }) {
  const [sets, setSets] = useState([])
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [review, setReview] = useState(null)
  const [assessments, setAssessments] = useState(null)
  // Linked to a club hub: the hub owns the qualifying times, so this meet picks from them instead of reading a PDF.
  const [fromHub, setFromHub] = useState(false)
  const [hubSets, setHubSets] = useState([])

  const load = async () => {
    const [own, everything] = await Promise.all([api.getQualificationOwnership(), api.getQualificationSets()])
    setFromHub(!!own.from_hub)
    setHubSets(everything.filter(row => row.from_hub && !row.meet_id))
    setSets(everything.filter(row => row.meet_id === meetId))
  }
  useEffect(() => { load().catch(() => {}) }, [meetId])

  const attach = async (setId, value) => {
    setBusy(true)
    try { await api.updateQualificationSet(setId, { meet_id: value }); await load() }
    catch (e) { alert(e.message) }
    setBusy(false)
  }

  const extract = async () => {
    if (!file) return
    setBusy(true)
    try {
      const result = await api.extractQualificationStandards(file, meetId)
      setReview(result)
      setFile(null)
      await load()
    } catch (e) { alert('Standards extraction failed: ' + e.message) }
    setBusy(false)
  }

  const openReview = async (setId) => {
    setBusy(true)
    try { setReview(await api.getQualificationSet(setId)); setAssessments(null) }
    catch (e) { alert(e.message) }
    setBusy(false)
  }

  const confirm = async () => {
    if (!review) return
    setBusy(true)
    try {
      const result = await api.confirmQualificationSet(review.id)
      setReview(result.standard_set)
      setAssessments(await api.getQualificationAssessments(review.id))
      await load()
    } catch (e) { alert('Could not confirm standards: ' + e.message) }
    setBusy(false)
  }

  const saveCorrections = async () => {
    if (!review) return
    setBusy(true)
    try {
      await api.updateQualificationSet(review.id, { rules: review.rules })
      const updated = await api.replaceQualificationStandards(review.id, review.standards.map(row => ({
        ...row, time: row.time_display,
      })))
      setReview(updated)
      await load()
    } catch (e) { alert('Could not save corrections: ' + e.message) }
    setBusy(false)
  }

  const compare = async (setId) => {
    setBusy(true)
    try {
      await api.recalculateQualifications(setId)
      setAssessments(await api.getQualificationAssessments(setId))
      setReview(await api.getQualificationSet(setId))
    } catch (e) { alert('Comparison failed: ' + e.message) }
    setBusy(false)
  }

  const rules = review?.rules || {}
  const statusStyle = {
    qualified: 'text-emerald-300', consideration: 'text-blue-300', chasing: 'text-amber-300',
    not_qualified: 'text-pool-400', unknown: 'text-pool-500',
  }

  return (
    <section className="bg-pool-800 rounded-xl p-4 space-y-3">
      <div>
        <h2 className="text-sm font-semibold text-pool-200">Qualification standards</h2>
        <p className="text-xs text-pool-500 mt-0.5">{fromHub
          ? "The club's qualifying times come from the club hub: change them on the hub's Qualifying page. For private swimmers, or a meet the hub doesn't hold, you can still upload your own."
          : 'The PDF is extracted once; later swimmer comparisons run locally.'}</p>
      </div>
      {fromHub && (
        <select value="" disabled={busy || !hubSets.length} onChange={e => e.target.value && attach(Number(e.target.value), meetId)}
          className="w-full bg-pool-700 border border-pool-600 rounded-lg p-2 text-xs text-pool-200">
          <option value="">{hubSets.length ? "Use the club hub's times for this meet…" : "No other qualifying times in the club hub"}</option>
          {hubSets.map(row => <option key={row.id} value={row.id}>{row.name}{row.season_label ? ` (${row.season_label})` : ''}</option>)}
        </select>
      )}
      {fromHub && <p className="text-[11px] text-pool-500">Or upload your own times:</p>}
      <div className="flex gap-2">
        <input type="file" accept=".pdf,image/*" onChange={e => setFile(e.target.files?.[0] || null)}
          className="min-w-0 flex-1 block text-xs text-pool-400 border border-pool-600 rounded-lg p-2 bg-pool-700" />
        <button onClick={extract} disabled={!file || busy} className="px-3 py-2 text-xs font-semibold bg-accent-600 text-on-accent rounded-lg disabled:opacity-40">
          {busy ? 'Working…' : 'Extract'}
        </button>
      </div>

      {sets.map(row => (
        <div key={row.id} className="border border-pool-700 rounded-xl p-3 flex items-center gap-3">
          <div className="flex-1 min-w-0">
            <p className="text-xs font-semibold text-pool-200 truncate">{row.name}</p>
            <p className="text-xs text-pool-500">{row.standard_count} standards · {row.from_hub ? 'from the club hub' : fromHub ? `my own · ${row.status}` : row.status}</p>
          </div>
          {row.from_hub && <button onClick={() => attach(row.id, null)} disabled={busy} className="text-xs text-pool-400">Remove</button>}
          <button onClick={() => openReview(row.id)} className="text-xs text-accent-400">{row.from_hub ? 'View' : 'Review'}</button>
          {row.status === 'confirmed' && <button onClick={() => compare(row.id)} className="text-xs text-teal-400">Compare</button>}
        </div>
      ))}

      {review && (
        <div className="bg-pool-900/45 border border-pool-700 rounded-xl p-3 space-y-3">
          <div className="flex justify-between gap-2">
            <div>
              <p className="text-sm font-semibold">{review.name}</p>
              <p className="text-xs text-pool-500">{review.from_hub ? "From the club hub's Qualifying page" : `${review.source_filename} · ${review.extraction_model}`}</p>
            </div>
            <button onClick={() => { setReview(null); setAssessments(null) }} className="text-xs text-pool-500">Close</button>
          </div>
          {(review.extraction_notes || []).map((note, index) => (
            <p key={index} className="text-xs text-amber-300 bg-amber-950/20 rounded-lg p-2">{note}</p>
          ))}
          {review.status === 'draft' ? (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <label className="text-pool-500">Age date<input type="date" value={rules.age_as_of_date || ''} onChange={e => setReview(p => ({ ...p, rules: { ...p.rules, age_as_of_date: e.target.value || null } }))} className="mt-1 w-full bg-pool-700 text-pool-200 rounded p-1.5 border border-pool-600" /></label>
              <label className="text-pool-500">Window start<input type="date" value={rules.qualification_window_start || ''} onChange={e => setReview(p => ({ ...p, rules: { ...p.rules, qualification_window_start: e.target.value || null } }))} className="mt-1 w-full bg-pool-700 text-pool-200 rounded p-1.5 border border-pool-600" /></label>
              <label className="text-pool-500">Window end<input type="date" value={rules.qualification_window_end || rules.entry_closing_date || ''} onChange={e => setReview(p => ({ ...p, rules: { ...p.rules, qualification_window_end: e.target.value || null } }))} className="mt-1 w-full bg-pool-700 text-pool-200 rounded p-1.5 border border-pool-600" /></label>
              <label className="text-pool-500">Licence levels<input value={(rules.accepted_license_levels || []).join(', ')} onChange={e => setReview(p => ({ ...p, rules: { ...p.rules, accepted_license_levels: e.target.value.split(',').map(v => Number(v.trim())).filter(Boolean) } }))} className="mt-1 w-full bg-pool-700 text-pool-200 rounded p-1.5 border border-pool-600" /></label>
              <label className="text-pool-500 col-span-2">Conversion rule<input value={rules.conversion_method || ''} onChange={e => setReview(p => ({ ...p, rules: { ...p.rules, conversion_method: e.target.value || null, long_course_conversions_accepted: !!e.target.value } }))} className="mt-1 w-full bg-pool-700 text-pool-200 rounded p-1.5 border border-pool-600" /></label>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div><span className="text-pool-500">Age date</span><p>{rules.age_as_of_date || 'Not specified'}</p></div>
              <div><span className="text-pool-500">Window</span><p>{rules.qualification_window_start || '?'} – {rules.qualification_window_end || rules.entry_closing_date || '?'}</p></div>
              <div><span className="text-pool-500">Licence levels</span><p>{(rules.accepted_license_levels || []).join(', ') || 'Not specified'}</p></div>
              <div><span className="text-pool-500">Conversion</span><p>{rules.conversion_method || (rules.long_course_conversions_accepted ? 'Allowed' : 'No conversion')}</p></div>
            </div>
          )}
          {rules.rules_summary && <p className="text-xs text-pool-300 leading-relaxed">{rules.rules_summary}</p>}
          <div className="max-h-64 overflow-auto border border-pool-700 rounded-lg">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-pool-700 text-pool-300"><tr>
                <th className="text-left p-2">Event</th><th className="text-left p-2">Group</th><th className="text-left p-2">Type</th><th className="text-right p-2">Time</th>
              </tr></thead>
              <tbody>{(review.standards || []).map(row => (
                <tr key={row.id} className="border-t border-pool-700/70">
                  <td className="p-2 whitespace-nowrap">{row.event_name} {row.course === "ANY" ? "(25m or 50m)" : row.course}</td>
                  <td className="p-2 whitespace-nowrap text-pool-400">{row.gender} · {row.age_label}</td>
                  <td className="p-2 capitalize text-pool-400">{row.standard_type}</td>
                  <td className="p-2 text-right font-mono">{review.status === 'draft' ? (
                    <input value={row.time_display || ''} onChange={e => setReview(previous => ({
                      ...previous, standards: previous.standards.map(item => item.id === row.id ? { ...item, time_display: e.target.value } : item),
                    }))} className="w-20 bg-pool-700 rounded px-1.5 py-1 text-right border border-pool-600" />
                  ) : row.time_display}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {review.status === 'draft' ? (
            <div className="space-y-2">
              <p className="text-xs text-amber-300">Check the rules and table against the PDF before confirming.</p>
              <div className="flex gap-2">
                <button onClick={saveCorrections} disabled={busy} className="flex-1 py-2 text-xs font-semibold bg-pool-700 rounded-lg disabled:opacity-40">Save corrections</button>
                <button onClick={confirm} disabled={busy} className="flex-1 py-2 text-xs font-semibold bg-emerald-700 rounded-lg disabled:opacity-40">Confirm and compare</button>
                <button onClick={async () => {
                  if (!window.confirm('Delete this extracted draft?')) return
                  await api.deleteQualificationSet(review.id); setReview(null); await load()
                }} className="px-3 py-2 text-xs text-red-400 bg-pool-700 rounded-lg">Delete draft</button>
              </div>
            </div>
          ) : <button onClick={() => compare(review.id)} disabled={busy} className="w-full py-2 text-xs font-semibold bg-teal-700 rounded-lg disabled:opacity-40">Recalculate from current swimmer times</button>}
        </div>
      )}

      {assessments && (
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-pool-400">Squad comparison</p>
          {assessments.swimmers.map(swimmer => (
            <details key={swimmer.swimmer_id} className="bg-pool-900/45 rounded-lg p-2.5">
              <summary className="list-none cursor-pointer flex justify-between gap-2">
                <span className="text-xs font-semibold">{swimmer.swimmer}</span>
                <span className={`text-xs capitalize ${statusStyle[swimmer.qualification_status] || 'text-pool-400'}`}>{swimmer.qualification_status.replace('_', ' ')}</span>
              </summary>
              <div className="mt-2 space-y-1">
                {swimmer.events.filter(event => event.status !== 'no_time').sort((a, b) => (a.gap_seconds ?? 999) - (b.gap_seconds ?? 999)).slice(0, 12).map((event, index) => (
                  <div key={`${event.standard_id}-${index}`} className="grid grid-cols-[1fr_auto] gap-2 text-xs border-t border-pool-700/60 pt-1">
                    <span>{event.event} · {event.standard_type} <span className="text-pool-500">({event.course === "ANY" ? "25m or 50m" : event.course})</span></span>
                    <span className={event.status === 'achieved' ? 'text-emerald-300' : event.status === 'chasing' ? 'text-amber-300' : 'text-pool-400'}>
                      {event.status === 'conversion_required' ? 'conversion needed' : event.best_time_display ? `${event.best_time_display} / ${event.standard_display}${event.gap_seconds > 0 ? ` (+${event.gap_seconds.toFixed(2)})` : ''}` : event.status}
                    </span>
                  </div>
                ))}
              </div>
            </details>
          ))}
        </div>
      )}
    </section>
  )
}

const RELAY_LEG_STROKES = { Medley: ['Back', 'Breast', 'Fly', 'Free'], Freestyle: ['Free', 'Free', 'Free', 'Free'] }
const relayLegLabel = (relayEvent, leg) =>
  (RELAY_LEG_STROKES[(relayEvent || '').includes('Medley') ? 'Medley' : 'Freestyle'] || [])[leg - 1] || ''
const blankRelay = () => ({
  relay_event: '4x50 Medley', team: '', team_time: '', relay_group: null,
  legs: [1, 2, 3, 4].map(leg => ({ leg, swimmer_id: '', time: '', splits: '' })),
})
const secondsText = (seconds) => {
  if (typeof seconds !== 'number') return ''
  const minutes = Math.floor(seconds / 60)
  const rest = (seconds - minutes * 60).toFixed(2)
  return minutes ? `${minutes}:${rest.padStart(5, '0')}` : rest
}

// Relay teams at a gala. Kept apart from individual results on purpose: a
// relay leg never counts towards PBs, qualifying times or targets.
function MeetRelaysPanel({ meetId, meet }) {
  const [data, setData] = useState(null)
  const [swimmers, setSwimmers] = useState([])
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.getMeetRelays(meetId).then(setData).catch(() => {})
  }, [meetId])

  const startForm = async (team) => {
    if (!swimmers.length) {
      try {
        const squad = await api.getSwimmers()
        setSwimmers(Array.isArray(squad) ? squad : [])
      } catch (_) { /* the form still opens */ }
    }
    setError('')
    if (!team) return setForm(blankRelay())
    setForm({
      relay_event: team.relay_event, team: team.team || '',
      team_time: team.team_time_seconds ? secondsText(team.team_time_seconds) : '', relay_group: team.relay_group,
      legs: [1, 2, 3, 4].map(leg => {
        const saved = team.legs.find(item => item.leg === leg)
        return {
          leg, swimmer_id: saved ? String(saved.swimmer_id) : '', time: saved ? secondsText(saved.time_seconds) : '',
          splits: saved?.splits ? saved.splits.map(secondsText).join(', ') : '',
        }
      }),
    })
  }

  const setLeg = (leg, field, value) => setForm(previous => ({
    ...previous, legs: previous.legs.map(item => item.leg === leg ? { ...item, [field]: value } : item),
  }))

  const save = async () => {
    setSaving(true)
    setError('')
    try {
      const legs = form.legs
        .filter(leg => leg.swimmer_id || leg.time)
        .map(leg => ({ leg: leg.leg, swimmer_id: Number(leg.swimmer_id), time: leg.time, splits: leg.splits || null }))
      setData(await api.saveMeetRelay(meetId, { ...form, legs }))
      setForm(null)
    } catch (e) {
      setError(e.message)
    }
    setSaving(false)
  }

  const remove = async (team) => {
    if (!window.confirm(`Delete the ${team.relay_event}${team.team ? ` ${team.team}` : ''} team?`)) return
    try { setData(await api.deleteMeetRelay(meetId, team.relay_group)) } catch (e) { alert(e.message) }
  }

  const meetIsOver = meet.date && new Date((meet.date_to || meet.date) + 'T23:59:59') < new Date()
  if (!data || (!meetIsOver && !data.teams.length && !data.lead_off_legs.length)) return null

  return (
    <section className="bg-pool-800 rounded-xl p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-pool-200">Relays</h2>
          <p className="text-[11px] text-pool-500 mt-0.5">
            Kept apart from individual results: relay swims never count towards PBs, qualifying times or targets.
          </p>
        </div>
        {!form && (
          <button onClick={() => startForm(null)} className="text-xs text-accent-400 shrink-0">Add relay</button>
        )}
      </div>

      {data.teams.map(team => (
        <div key={team.relay_group} className="border border-pool-700/60 rounded-lg p-3 space-y-1">
          <div className="flex items-center gap-2">
            <p className="text-xs font-semibold text-pool-200 flex-1">
              {team.relay_event}{team.team ? ` · ${team.team}` : ''}
              {team.team_time_seconds ? <span className="text-pool-400 font-normal"> · {secondsText(team.team_time_seconds)}</span> : null}
            </p>
            <button onClick={() => startForm(team)} className="text-[11px] text-accent-400">Edit</button>
            <button onClick={() => remove(team)} className="text-[11px] text-pool-500">Delete</button>
          </div>
          {team.legs.map(leg => (
            <p key={leg.id} className="text-xs text-pool-300 flex gap-2">
              <span className="w-14 text-pool-500 shrink-0">Leg {leg.leg} {relayLegLabel(team.relay_event, leg.leg)}</span>
              <span className="flex-1 min-w-0 truncate">{leg.swimmer_name}</span>
              <span className="tabular-nums">{secondsText(leg.time_seconds)}</span>
              {leg.splits?.length ? <span className="text-pool-500 tabular-nums">({leg.splits.map(secondsText).join(', ')})</span> : null}
            </p>
          ))}
        </div>
      ))}

      {data.lead_off_legs.length > 0 && (
        <div className="space-y-1">
          <p className="text-[11px] uppercase tracking-wide text-pool-500">Relay swims from results files</p>
          {data.lead_off_legs.map(leg => (
            <p key={leg.id} className="text-xs text-pool-300 flex gap-2">
              <span className="flex-1 min-w-0 truncate">{leg.swimmer_name} · {leg.event}</span>
              <span className="tabular-nums">{secondsText(leg.time_seconds)}</span>
            </p>
          ))}
        </div>
      )}

      {!form && !data.teams.length && !data.lead_off_legs.length && (
        <p className="text-xs text-pool-500">No relays recorded for this gala.</p>
      )}

      {form && (
        <div className="border border-pool-700/60 rounded-lg p-3 space-y-2">
          <div className="flex gap-2">
            <select value={form.relay_event} onChange={e => setForm({ ...form, relay_event: e.target.value })}
              className="flex-1 bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-sm">
              {data.relay_events.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
            <input value={form.team} onChange={e => setForm({ ...form, team: e.target.value })} placeholder="Team (A, Mixed B)"
              className="w-32 bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-sm" />
          </div>
          {form.legs.map(leg => (
            <div key={leg.leg} className="space-y-1">
              <div className="flex gap-2 items-center">
                <span className="w-16 text-[11px] text-pool-400 shrink-0">
                  Leg {leg.leg} {relayLegLabel(form.relay_event, leg.leg)}
                </span>
                <select value={leg.swimmer_id} onChange={e => setLeg(leg.leg, 'swimmer_id', e.target.value)}
                  className="flex-1 min-w-0 bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-sm">
                  <option value="">Swimmer…</option>
                  {swimmers.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <input value={leg.time} onChange={e => setLeg(leg.leg, 'time', e.target.value)} placeholder="Time"
                  inputMode="decimal" className="w-20 bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-sm text-right tabular-nums" />
              </div>
              <input value={leg.splits} onChange={e => setLeg(leg.leg, 'splits', e.target.value)}
                placeholder="Splits, optional (e.g. 14.20, 30.10)"
                className="w-full bg-pool-700/60 border border-pool-600 rounded-lg px-2 py-1 text-xs tabular-nums" />
            </div>
          ))}
          <input value={form.team_time} onChange={e => setForm({ ...form, team_time: e.target.value })}
            placeholder="Team time, optional" inputMode="decimal"
            className="w-full bg-pool-700 border border-pool-600 rounded-lg px-2 py-1.5 text-sm tabular-nums" />
          <p className="text-[11px] text-pool-500">Legs 2 to 4 are recorded as flying starts.</p>
          {error && <p className="text-xs text-red-300">{error}</p>}
          <div className="flex gap-2">
            <button onClick={save} disabled={saving}
              className="flex-1 bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2 text-sm font-semibold">
              {saving ? 'Saving…' : 'Save relay'}
            </button>
            <button onClick={() => setForm(null)} className="px-3 text-xs text-pool-400">Cancel</button>
          </div>
        </div>
      )}
    </section>
  )
}

function MeetResultsPanel({ meetId, meet }) {
  const [data, setData] = useState(null)
  const [times, setTimes] = useState({})
  const [days, setDays] = useState({})   // rowKey -> 'YYYY-MM-DD', the day each race was swum
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [errors, setErrors] = useState([])
  const [pastedPages, setPastedPages] = useState([])
  const [pasteCourse, setPasteCourse] = useState('')
  const [typedCourse, setTypedCourse] = useState('')   // a gala with no pool length: asked before typed times save
  const [courseSet, setCourseSet] = useState('')
  const [readingPaste, setReadingPaste] = useState(false)
  const [pasteSummary, setPasteSummary] = useState(null)
  const [untied, setUntied] = useState(null)
  const [finding, setFinding] = useState(false)

  const rowKey = (row) => `${row.swimmer_id}::${row.canonical_event}::${row.round || ''}`

  const showResults = (result) => {
    setData({
      meet: result.meet, rows: result.rows, days: result.days || [],
      recorded_count: result.recorded_count, pasted_count: result.pasted_count || 0,
    })
    setTimes(Object.fromEntries(result.rows.map(row => [rowKey(row), row.recorded_time || ''])))
    setDays(Object.fromEntries(result.rows.map(row => [rowKey(row), row.date || ''])))
  }

  const load = async () => showResults(await api.getMeetResults(meetId))

  useEffect(() => { load().catch(() => {}) }, [meetId])

  // Each paste adds a page, so a club whose results run over several pages
  // can paste them one after another.
  const handlePasteResults = (e) => {
    e.preventDefault()
    const html = slimPastedHtml(e.clipboardData.getData('text/html'))
    const text = e.clipboardData.getData('text/plain')
    if (!html && !text.trim()) return
    setPastedPages(pages => [...pages, { html, text }])
    setPasteSummary(null)
  }

  const readPastedResults = async () => {
    setReadingPaste(true)
    try {
      const result = await api.importPastedResults(meetId, pastedPages, pasteCourse)
      setPasteSummary(result)
      setPastedPages([])
      showResults(result)
    } catch (e) {
      alert('Could not read the results: ' + e.message)
    }
    setReadingPaste(false)
  }

  // For a results page pasted into the wrong gala: take its swims off so they
  // can be pasted into the right one.
  const removePasted = async () => {
    const count = data.pasted_count
    if (!window.confirm(
      `Take off the ${count} time${count === 1 ? '' : 's'} pasted from swimmingresults.org? ` +
      'Times typed in or from a results file stay.'
    )) return
    setReadingPaste(true)
    try {
      showResults(await api.removePastedResults(meetId))
      setPasteSummary(null)
    } catch (e) {
      alert('Could not take the pasted times off: ' + e.message)
    }
    setReadingPaste(false)
  }

  // Swims already imported from around this gala's dates that aren't tied to
  // any gala, grouped by what the results file called the gala.
  const [lookedFar, setLookedFar] = useState(false)
  const findUntied = async (far = false) => {
    setFinding(true)
    try {
      setUntied((await api.getUntiedSwims(meetId, far)).groups)
      setLookedFar(far)
    } catch (e) {
      alert('Could not look for swims: ' + e.message)
    }
    setFinding(false)
  }

  const tieGroup = async (group) => {
    setFinding(true)
    try {
      const result = await api.tieSwimsToMeet(meetId, [group.results_name || ''], lookedFar)
      showResults(result)
      setUntied(previous => previous.filter(item => item !== group))
    } catch (e) {
      alert('Could not add those swims: ' + e.message)
    }
    setFinding(false)
  }

  const save = async () => {
    setSaving(true)
    setErrors([])
    try {
      const result = await api.saveMeetResults(meetId, data.rows.map(row => ({
        swimmer_id: row.swimmer_id,
        event: row.event,
        round: row.round || null,
        time: times[rowKey(row)] || '',
        date: days[rowKey(row)] || null,
      })), typedCourse || null)
      if (typedCourse) setCourseSet(typedCourse)
      setErrors(result.errors || [])
      showResults(result)
    } catch (e) { alert(`Could not save results: ${e.message}`) }
    setSaving(false)
  }

  const meetIsOver = meet.date && new Date((meet.date_to || meet.date) + 'T23:59:59') < new Date()
  if (!data || (!data.rows.length && !meetIsOver)) return null
  const bySwimmer = data.rows.reduce((acc, row) => {
    (acc[row.swimmer_name] = acc[row.swimmer_name] || []).push(row)
    return acc
  }, {})
  // A gala over more than one day: each result says which day it was swum.
  const multiDay = data.days.length > 1
  const dayLabel = (iso) => new Date(iso + 'T12:00:00')
    .toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
  const offTimetable = data.rows.filter(row =>
    times[rowKey(row)] && row.timetable_date && days[rowKey(row)] !== row.timetable_date)
  const useTimetableDays = () => setDays(previous => ({
    ...previous,
    ...Object.fromEntries(offTimetable.map(row => [rowKey(row), row.timetable_date])),
  }))

  return (
    <section className="bg-pool-800 rounded-xl p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-pool-200">Results</h2>
          <p className="text-xs text-pool-400 mt-0.5">
            {data.recorded_count > 0
              ? `${data.recorded_count} of ${data.rows.length} swims recorded`
              : meetIsOver ? 'No results recorded yet' : `${data.rows.length} swims entered`}
          </p>
        </div>
        <button onClick={() => setOpen(!open)} className="text-xs text-accent-400 shrink-0">
          {open ? 'Close' : data.recorded_count > 0 ? 'Edit results' : 'Add results'}
        </button>
      </div>

      {open && meet.date && (
        <div className="rounded-lg border border-pool-700/60 p-3 space-y-2">
          <p className="text-xs font-semibold text-pool-300">Already imported?</p>
          <p className="text-[11px] text-pool-500 leading-relaxed">
            If this gala&apos;s results came in with a results file, find them here and add them to this gala.
            The gala remembers the name the file uses, so later imports join it by themselves.
          </p>
          {untied === null ? (
            <button onClick={() => findUntied(false)} disabled={finding}
              className="w-full bg-pool-700 border border-pool-600 disabled:opacity-40 rounded-lg py-2 text-sm font-semibold">
              {finding ? 'Looking…' : 'Find its swims already in the app'}
            </button>
          ) : (
            <div className="space-y-2">
              {untied.length === 0 && (
                <p className="text-[11px] text-pool-400">
                  {lookedFar
                    ? 'No swims from two months either side are waiting for a gala. Paste its results below instead.'
                    : 'No swims from around these dates are waiting for a gala.'}
                </p>
              )}
              {!lookedFar && (
                <button onClick={() => findUntied(true)} disabled={finding}
                  className="w-full text-left text-[11px] text-accent-400 disabled:opacity-40">
                  {finding ? 'Looking…' : 'Not there? The results may have the wrong dates: look two months either side'}
                </button>
              )}
              {untied.map(group => (
                <div key={group.results_name || '(no gala name)'} className="rounded-lg bg-pool-700/50 p-2.5 space-y-1.5">
                  <p className="text-xs text-pool-100">{group.results_name || 'No gala name in the file'}</p>
                  <p className="text-[11px] text-pool-400">
                    {group.swims} swim{group.swims === 1 ? '' : 's'} · {group.first_date}
                    {group.last_date !== group.first_date ? ` to ${group.last_date}` : ''}
                    {group.courses.length ? ` · ${group.courses.join(', ')}` : ''}
                    {!group.course_matches && <span className="text-amber-300"> · not this gala&apos;s course</span>}
                  </p>
                  {group.off_dates > 0 && (
                    <p className="text-[11px] text-amber-300">
                      {group.off_dates === group.swims ? 'Not' : `${group.off_dates} not`} on this gala&apos;s dates.
                      Adding them moves them onto its days; check each race&apos;s day after.
                    </p>
                  )}
                  <p className="text-[11px] text-pool-500">{group.swimmers.join(', ')}</p>
                  <button onClick={() => tieGroup(group)} disabled={finding}
                    className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-1.5 text-xs font-semibold">
                    Add these {group.swims} to this gala
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {open && (
        <div className="rounded-lg border border-pool-700/60 p-3 space-y-2">
          <p className="text-xs font-semibold text-pool-300">Paste from swimmingresults.org</p>
          <p className="text-[11px] text-pool-500 leading-relaxed">
            On swimmingresults.org open Results by club, choose your club and this meet, select the whole
            page and copy it, then paste below. If the results run over more than one page, paste each one.
            Only swimmers in the app are added, and times already here are skipped.
          </p>
          {!meet.course && (
            <select value={pasteCourse} onChange={e => setPasteCourse(e.target.value)}
              className="w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none">
              <option value="">Course — read from the meet name</option>
              <option value="SCM">Short course (25m)</option>
              <option value="LCM">Long course (50m)</option>
            </select>
          )}
          <textarea
            rows={2}
            value=""
            onChange={() => {}}
            onPaste={handlePasteResults}
            placeholder={pastedPages.length
              ? `✓ ${pastedPages.length} page${pastedPages.length === 1 ? '' : 's'} pasted — paste the next page, or read them`
              : 'Tap and hold here, then Paste'}
            className={`w-full rounded-lg px-3 py-2 text-sm border focus:outline-none resize-none ${
              pastedPages.length
                ? 'bg-emerald-900/20 border-emerald-700 placeholder:text-emerald-300'
                : 'bg-pool-700 border-pool-600 focus:border-accent-500'
            }`}
          />
          <div className="flex gap-2">
            <button onClick={readPastedResults} disabled={readingPaste || !pastedPages.length}
              className="flex-1 bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2 text-sm font-semibold">
              {readingPaste ? 'Reading…' : 'Add pasted results'}
            </button>
            {pastedPages.length > 0 && !readingPaste && (
              <button onClick={() => setPastedPages([])} className="px-3 text-xs text-pool-400">Clear</button>
            )}
          </div>
          {pasteSummary && (
            <div className="rounded-lg bg-emerald-900/20 border border-emerald-800/40 px-3 py-2 space-y-1">
              <p className="text-[11px] text-emerald-300">
                {pasteSummary.times_added} time{pasteSummary.times_added === 1 ? '' : 's'} added
                for {pasteSummary.swimmers_matched} swimmer{pasteSummary.swimmers_matched === 1 ? '' : 's'}
                {pasteSummary.already_in_app > 0 && ` · ${pasteSummary.already_in_app} already in the app`}
                {pasteSummary.times_corrected > 0 && ` · ${pasteSummary.times_corrected} corrected to the published time`}
              </p>
              {pasteSummary.meet_title && (
                <p className="text-[11px] text-pool-400">From: {pasteSummary.meet_title}</p>
              )}
              {pasteSummary.swimmers_not_in_app.length > 0 && (
                <p className="text-[11px] text-pool-500">
                  Not in the app, left out: {pasteSummary.swimmers_not_in_app.join(', ')}
                </p>
              )}
              {pasteSummary.not_timed.length > 0 && (
                <p className="text-[11px] text-pool-500">No time: {pasteSummary.not_timed.join('; ')}</p>
              )}
            </div>
          )}
          {data.pasted_count > 0 && !readingPaste && (
            <button onClick={removePasted} className="w-full text-left text-[11px] text-red-300">
              Pasted into the wrong gala? Take off the {data.pasted_count} pasted
              time{data.pasted_count === 1 ? '' : 's'}, then paste them into the right one.
            </button>
          )}
        </div>
      )}

      {open && data.rows.length > 0 && (
        <div className="space-y-3">
          <p className="text-[11px] text-pool-500">
            Enter times as 1:02.45 or 62.45. Saved times go into each swimmer&apos;s times history.
            Clearing a box removes that result.
            {multiDay && ' Choose the day each race was swum, then save.'}
          </p>
          {multiDay && offTimetable.length > 0 && (
            <button onClick={useTimetableDays}
              className="w-full bg-pool-700 border border-pool-600 rounded-lg py-2 text-xs font-semibold">
              Use the timetable&apos;s day for {offTimetable.length} race{offTimetable.length === 1 ? '' : 's'}
            </button>
          )}
          {Object.entries(bySwimmer).map(([name, rows]) => (
            <div key={name} className="border border-pool-700/60 rounded-lg p-3 space-y-2">
              <p className="text-xs font-semibold text-pool-300">{name}</p>
              {rows.map(row => (
                <div key={rowKey(row)} className="flex items-center gap-2">
                  <span className="flex-1 text-xs text-pool-400 min-w-0 truncate">
                    {row.event}
                    {row.round && <span className="text-pool-500"> · {ROUND_LABELS[row.round] || row.round}</span>}
                    {row.target_time && <span className="text-pool-600"> · target {row.target_time}</span>}
                  </span>
                  {multiDay && times[rowKey(row)] && (
                    <select
                      value={days[rowKey(row)] || ''}
                      onChange={e => setDays({ ...days, [rowKey(row)]: e.target.value })}
                      aria-label="Day swum"
                      className="w-28 shrink-0 bg-pool-700 rounded-lg px-1.5 py-1.5 text-xs border border-pool-600 focus:border-accent-500 focus:outline-none"
                    >
                      {!days[rowKey(row)] && <option value="">Day?</option>}
                      {[...new Set([...data.days, days[rowKey(row)]].filter(Boolean))].sort().map(day => (
                        <option key={day} value={day}>{dayLabel(day)}</option>
                      ))}
                    </select>
                  )}
                  <input
                    inputMode="decimal"
                    placeholder="—"
                    value={times[rowKey(row)] ?? ''}
                    onChange={e => setTimes({ ...times, [rowKey(row)]: e.target.value })}
                    className="w-24 bg-pool-700 rounded-lg px-2 py-1.5 text-sm text-right tabular-nums border border-pool-600 focus:border-accent-500 focus:outline-none"
                  />
                </div>
              ))}
            </div>
          ))}
          {errors.length > 0 && (
            <div className="rounded-lg bg-amber-900/20 border border-amber-800/40 px-3 py-2 space-y-1">
              {errors.map((message, index) => (
                <p key={index} className="text-[11px] text-amber-300">{message}</p>
              ))}
            </div>
          )}
          {!meet.course && !courseSet && (
            <label className="block space-y-1">
              <span className="text-[11px] text-amber-300">
                This gala has no pool length. Choose one so the times go into the right event and count toward PBs.
              </span>
              <select value={typedCourse} onChange={e => setTypedCourse(e.target.value)}
                className="w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none">
                <option value="">Short or long course?</option>
                <option value="SCM">Short course (25m)</option>
                <option value="LCM">Long course (50m)</option>
              </select>
            </label>
          )}
          <button onClick={save} disabled={saving}
            className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-xl py-2.5 text-sm font-semibold">
            {saving ? 'Saving…' : 'Save results'}
          </button>
        </div>
      )}

      {/* Every recorded swim, by swimmer. A long gala scrolls inside the panel. */}
      {!open && data.recorded_count > 0 && (
        <div className="max-h-[28rem] overflow-y-auto overscroll-contain space-y-2 pr-1">
          {Object.entries(bySwimmer).map(([name, rows]) => {
            const swum = rows.filter(row => row.recorded_time)
            if (!swum.length) return null
            return (
              <div key={name}>
                <p className="text-[11px] font-semibold text-pool-400 pt-1">{name}</p>
                <div className="divide-y divide-pool-700/40">
                  {swum.map(row => (
                    <div key={rowKey(row)} className="flex items-center justify-between py-1.5">
                      <span className="text-xs text-pool-300 min-w-0 truncate">
                        {row.event}
                        {row.round && <span className="text-pool-500"> · {ROUND_LABELS[row.round] || row.round}</span>}
                        {multiDay && row.date && <span className="text-pool-500"> · {dayLabel(row.date)}</span>}
                      </span>
                      <span className="text-sm text-pool-100 tabular-nums shrink-0 ml-2 flex items-center gap-1.5">
                        {row.lanewatch_log_id && <LaneWatchMark className="h-3.5" label="Analysed in LaneWatch" />}
                        {row.recorded_time}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}


export default function MeetDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [meet, setMeet] = useState(null)
  const [swimmers, setSwimmers] = useState([])
  const [showAddSwimmer, setShowAddSwimmer] = useState(false)
  const [assignForm, setAssignForm] = useState({ swimmer_id: '', events: [], priority: 'A', target_times: {}, notes: '' })
  const [editingTarget, setEditingTarget] = useState(null) // target id being edited
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [scheduleFile, setScheduleFile] = useState(null)
  const [entriesFile, setEntriesFile] = useState(null)
  const [pastedEntries, setPastedEntries] = useState(null) // { html, text }
  const [extractingSchedule, setExtractingSchedule] = useState(false)
  const [extractingEntries, setExtractingEntries] = useState(false)
  const [scheduleExtracted, setScheduleExtracted] = useState(null)
  const [entriesExtracted, setEntriesExtracted] = useState(null)
  const [combining, setCombining] = useState(false)
  const [raceAnalysis, setRaceAnalysis] = useState(null)
  const [analysingMeet, setAnalysingMeet] = useState(false)
  const [editingDetails, setEditingDetails] = useState(false)
  const [detailsForm, setDetailsForm] = useState(null)
  const [savingDetails, setSavingDetails] = useState(false)
  const [showTimetableForm, setShowTimetableForm] = useState(false)
  const [editingMeetSession, setEditingMeetSession] = useState(null)
  const [timetableSaving, setTimetableSaving] = useState(false)
  const [timetableForm, setTimetableForm] = useState({
    name: '', date: '', warm_up_time: '', start_time: '', end_time: '', events_text: '', notes: '', order_index: 0,
  })

  const load = async () => {
    const [m, sq] = await Promise.all([api.getMeet(id), api.getSwimmers({ active: true })])
    setMeet(m)
    setSwimmers(sq)
  }

  useEffect(() => { load() }, [id])

  if (!meet) return <div className="p-4 text-pool-400">Loading…</div>

  const assignedIds = new Set(meet.targets.map(t => t.swimmer_id))
  // who can enter: { ok: true | false | null (the coach decides), reason }
  const canEnter = sid => (meet.eligibility || {})[String(sid)] || { ok: true, reason: '' }
  const unassigned = swimmers.filter(s => !assignedIds.has(s.id))
  // swimmers who can enter first, then those the coach decides on, then those who can't
  const pickOrder = [true, null, false].map(ok => unassigned.filter(s => canEnter(s.id).ok === ok))

  const toggleEvent = (ev) => {
    setAssignForm(f => ({
      ...f,
      events: f.events.includes(ev) ? f.events.filter(e => e !== ev) : [...f.events, ev],
    }))
  }

  const openAddSwimmer = () => {
    setEditingTarget(null)
    setAssignForm({ swimmer_id: (pickOrder[0][0] || pickOrder[1][0] || unassigned[0])?.id || '', events: [], priority: 'A', target_times: {}, notes: '' })
    setShowAddSwimmer(true)
  }

  const openEditTarget = (t) => {
    setEditingTarget(t.id)
    setAssignForm({ swimmer_id: t.swimmer_id, events: t.events || [], priority: t.priority || 'A', target_times: t.target_times || {}, notes: t.notes || '' })
    setShowAddSwimmer(true)
  }

  const saveAssignment = async () => {
    if (!assignForm.swimmer_id || assignForm.events.length === 0) return
    setSaving(true)
    try {
      if (editingTarget) {
        await api.updateMeetTarget(id, editingTarget, {
          events: assignForm.events,
          priority: assignForm.priority,
          target_times: assignForm.target_times,
          notes: assignForm.notes,
        })
      } else {
        await api.addMeetTarget(id, {
          swimmer_id: parseInt(assignForm.swimmer_id),
          events: assignForm.events,
          priority: assignForm.priority,
          target_times: assignForm.target_times,
          notes: assignForm.notes,
        })
      }
      setShowAddSwimmer(false)
      load()
    } catch (e) { alert(e.message) }
    setSaving(false)
  }

  const removeTarget = async (targetId) => {
    await api.deleteMeetTarget(id, targetId)
    load()
  }

  const openDetailsForm = () => {
    setDetailsForm({
      name: meet.name || '',
      date: meet.date || '',
      date_to: meet.date_to || '',
      location: meet.location || '',
      course: meet.course || '',
      level: meet.level || '',
      licence_level: meet.licence_level ? String(meet.licence_level) : '',
      warm_up_time: meet.warm_up_time || '',
      notes: meet.notes || '',
      entry_rule: meet.entry_rule || 'open',
      entry_note: meet.entry_note || '',
    })
    setEditingDetails(true)
  }

  const saveDetails = async () => {
    if (!detailsForm.name.trim()) return
    setSavingDetails(true)
    try {
      const updated = await api.updateMeet(id, {
        name: detailsForm.name.trim(),
        date: detailsForm.date || null,
        date_to: detailsForm.date_to || null,
        location: detailsForm.location.trim() || null,
        course: detailsForm.course || null,
        level: detailsForm.level || null,
        licence_level: detailsForm.licence_level ? Number(detailsForm.licence_level) : null,
        warm_up_time: detailsForm.warm_up_time || null,
        notes: detailsForm.notes.trim() || null,
        entry_rule: detailsForm.entry_rule,
        entry_note: detailsForm.entry_rule === 'open' ? null : (detailsForm.entry_note.trim() || null),
      })
      setMeet(updated)
      setEditingDetails(false)
    } catch (e) { alert(`Could not save the meet details: ${e.message}`) }
    setSavingDetails(false)
  }

  const deleteMeet = async () => {
    if (meet.from_hub) {
      // On the club hub's calendar: hidden here, still the hub's.
      if (!window.confirm(`Hide "${meet.name}"? It stays on the club hub's calendar; you can show it again from the meets list.`)) return
      setDeleting(true)
      try { await api.hideMeet(id, true); navigate('/meets') } catch (e) { alert(e.message); setDeleting(false) }
      return
    }
    if (!window.confirm(`Delete "${meet.name}"? This cannot be undone.`)) return
    setDeleting(true)
    await api.deleteMeet(id)
    navigate('/meets')
  }

  const handleExtractSchedule = async () => {
    if (!scheduleFile) {
      alert('Please select a schedule file')
      return
    }
    setExtractingSchedule(true)
    try {
      const result = await api.extractSchedule(id, scheduleFile)
      setScheduleExtracted(result)
      setScheduleFile(null)
    } catch (e) {
      alert('Error extracting schedule: ' + e.message)
    }
    setExtractingSchedule(false)
  }

  const handleExtractEntries = async () => {
    if (!entriesFile) {
      alert('Please select an entries file')
      return
    }
    setExtractingEntries(true)
    try {
      const result = await api.extractEntries(id, entriesFile)
      setEntriesExtracted(result)
      setEntriesFile(null)
    } catch (e) {
      alert('Error extracting entries: ' + e.message)
    }
    setExtractingEntries(false)
  }

  const handlePasteEntries = (e) => {
    e.preventDefault()
    const html = slimPastedHtml(e.clipboardData.getData('text/html'))
    const text = e.clipboardData.getData('text/plain')
    if (!html && !text.trim()) return
    setPastedEntries({ html, text })
  }

  const handleExtractPastedEntries = async () => {
    if (!pastedEntries) return
    setExtractingEntries(true)
    try {
      const result = await api.extractEntriesFromPaste(id, { html: pastedEntries.html, text: pastedEntries.text })
      setEntriesExtracted(result)
      // Gala Organiser pages also list the sessions, so the timetable comes for free.
      if (result.schedule && !scheduleExtracted) setScheduleExtracted(result.schedule)
      setPastedEntries(null)
    } catch (e) {
      alert('Error reading pasted entries: ' + e.message)
    }
    setExtractingEntries(false)
  }

  const handleCombineAndAssign = async () => {
    if (!scheduleExtracted || !entriesExtracted) {
      alert('Please extract both schedule and entries first')
      return
    }
    setCombining(true)
    try {
      await api.importMeetTimetable(id, { ...scheduleExtracted, replace: true })
      await api.combineExtractions(id, {
        events: scheduleExtracted.events || [],
        swimmers: entriesExtracted.swimmers || {},
        entry_times: entriesExtracted.entry_times || {},
        auto_assign: true,
      })
      setScheduleExtracted(null)
      setEntriesExtracted(null)
      load()
    } catch (e) {
      alert('Error combining extractions: ' + e.message)
    }
    setCombining(false)
  }

  const openTimetableForm = (session = null) => {
    setEditingMeetSession(session?.id || null)
    setTimetableForm(session ? {
      ...session,
      date: session.date || '',
      warm_up_time: session.warm_up_time || '',
      start_time: session.start_time || '',
      end_time: session.end_time || '',
      notes: session.notes || '',
      events_text: (session.events || []).map(event => {
        if (typeof event === 'string') return event
        return `${event.number ? `${event.number}. ` : ''}${event.name || ''}${event.start_time ? ` @ ${event.start_time}` : ''}`
      }).join('\n'),
    } : {
      name: '', date: meet.date || '', warm_up_time: '', start_time: '', end_time: '',
      events_text: '', notes: '', order_index: meet.timetable?.length || 0,
    })
    setShowTimetableForm(true)
  }

  const parseTimetableEvents = (text) => text.split('\n').map(line => line.trim()).filter(Boolean).map(line => {
    const match = line.match(/^(?:(\d+[A-Za-z]?)\.\s*)?(.*?)(?:\s+@\s+(\d{1,2}:\d{2}))?$/)
    return { number: match?.[1] || null, name: match?.[2] || line, start_time: match?.[3] || null }
  })

  const saveTimetableSession = async () => {
    if (!timetableForm.name.trim()) return
    setTimetableSaving(true)
    const payload = {
      ...timetableForm,
      date: timetableForm.date || null,
      warm_up_time: timetableForm.warm_up_time || null,
      start_time: timetableForm.start_time || null,
      end_time: timetableForm.end_time || null,
      notes: timetableForm.notes || null,
      events: parseTimetableEvents(timetableForm.events_text),
    }
    delete payload.events_text
    try {
      if (editingMeetSession) await api.updateMeetSession(id, editingMeetSession, payload)
      else await api.createMeetSession(id, payload)
      setShowTimetableForm(false)
      await load()
    } catch (e) { alert(e.message) }
    setTimetableSaving(false)
  }

  const saveExtractedTimetable = async () => {
    setTimetableSaving(true)
    try {
      await api.importMeetTimetable(id, { ...scheduleExtracted, replace: true })
      setScheduleExtracted(null)
      await load()
    } catch (e) { alert(e.message) }
    setTimetableSaving(false)
  }

  const daysUntil = meet.date
    ? Math.ceil((new Date(meet.date + 'T00:00:00') - new Date()) / 86400000)
    : null

  return (
    <div className="p-4 space-y-4">
      {/* Header */}
      <div className="flex items-start gap-3 pt-2">
        <Link to="/meets" className="text-pool-400 text-2xl mt-0.5">‹</Link>
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <h1 className="text-lg font-bold leading-tight">{meet.name}</h1>
            <button
              onClick={editingDetails ? () => setEditingDetails(false) : openDetailsForm}
              className="text-xs text-accent-400 shrink-0 px-1 py-0.5"
            >
              {editingDetails ? 'Cancel' : 'Edit'}
            </button>
          </div>
          <p className="text-pool-400 text-xs mt-0.5">
            {fmtDateRange(meet.date, meet.date_to)}
            {meet.location ? ` · ${meet.location}` : ''}
            {meet.from_hub ? ' · club hub calendar' : ''}
          </p>
          {!meet.course && !editingDetails && (
            <div className="mt-2 rounded-lg border border-amber-800/50 bg-amber-900/15 px-3 py-2 space-y-1.5">
              <p className="text-[11px] text-amber-300">
                No pool length set. Times from this gala sit apart from both pools&apos; histories and can&apos;t show as PBs until it&apos;s set.
              </p>
              <div className="flex gap-2">
                {[['SCM', 'Short course (25m)'], ['LCM', 'Long course (50m)']].map(([c, label]) => (
                  <button key={c} type="button"
                    onClick={async () => {
                      try { setMeet(await api.updateMeet(id, { course: c })) } catch (e) { alert(`Could not save: ${e.message}`) }
                    }}
                    className="flex-1 bg-pool-700 text-pool-100 rounded py-1.5 text-xs font-semibold">
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )}
          {(meet.parts || []).length > 1 && (
            <div className="mt-1.5">
              <p className="text-[11px] text-pool-500">
                One gala raced over {meet.parts.length} {meet.parts[0].label?.startsWith('Weekend') ? 'weekends' : 'parts'}; normal training in between.
              </p>
              <div className="flex flex-wrap gap-1.5 mt-1">
                {meet.parts.map(part => (
                  <span key={part.number} className="text-xs bg-pool-700/70 rounded px-2 py-0.5 text-pool-200">
                    <span className="font-semibold">{part.label}</span> · {fmtDateRange(part.first, part.last)}
                  </span>
                ))}
              </div>
            </div>
          )}
          <div className="flex flex-wrap gap-1.5 mt-2">
            {meet.course && (
              <span className="text-xs bg-pool-700 rounded px-2.5 py-0.5 text-pool-200">{meet.course}</span>
            )}
            {meet.level && (
              <span className={`text-xs rounded px-2.5 py-0.5 font-medium ${
                { club: 'bg-pool-700 text-pool-300', county: 'bg-emerald-900 text-emerald-200', regional: 'bg-blue-900 text-blue-200', national: 'bg-purple-900 text-purple-200', international: 'bg-amber-900 text-amber-200' }[meet.level] || 'bg-pool-700 text-pool-300'
              }`}>
                {LEVEL_LABELS[meet.level] || meet.level}
              </span>
            )}
            {meet.licence_level && (
              <span className="text-xs bg-pool-700 rounded px-2.5 py-0.5 text-pool-200" title="Swim England meet licence">
                Level {meet.licence_level} licence
              </span>
            )}
            <EntryRuleChip meet={meet} />
            {meet.warm_up_time && (
              <span className="text-xs bg-pool-700 rounded px-2.5 py-0.5 text-pool-300">
                Warm-up {meet.warm_up_time}
              </span>
            )}
            {daysUntil !== null && daysUntil >= 0 && (
              <span className={`text-xs rounded px-2.5 py-0.5 font-medium ${daysUntil <= 7 ? 'bg-amber-900 text-amber-200' : 'bg-emerald-900/50 text-emerald-300'}`}>
                {daysUntil === 0 ? 'Today' : daysUntil === 1 ? 'Tomorrow' : `${daysUntil} days`}
              </span>
            )}
            <Link to={`/meets/${meet.id}/day-sheet`}
              className="text-xs bg-accent-500/20 text-accent-300 rounded px-2.5 py-0.5 font-medium">
              Day sheet
            </Link>
          </div>
          {meet.entry_rule && meet.entry_rule !== 'open' && (() => {
            const can = swimmers.filter(sw => canEnter(sw.id).ok === true).length
            return (
              <p className="text-xs text-pool-300 mt-2">
                {meet.entry_rule_label}{meet.entry_note ? ` · ${meet.entry_note}` : ''}
                {meet.entry_rule !== 'selected' && swimmers.length > 0 && (
                  <span className="text-pool-500"> · {swimmers.every(sw => canEnter(sw.id).ok === null)
                    ? 'load the qualifying times below to check who has made one'
                    : `${can} of ${swimmers.length} swimmers can enter`}</span>
                )}
              </p>
            )
          })()}
        </div>
      </div>

      {editingDetails && detailsForm && (
        <div className="bg-pool-800 rounded-xl p-4 space-y-3">
          <p className="text-xs font-semibold text-pool-400 uppercase tracking-wide">Meet details</p>
          {meet.from_hub && (
            <p className="text-xs text-pool-400">From the club hub's calendar: its name, dates, venue, level and entry are changed there by leadership. The rest is yours.</p>
          )}
          <input
            placeholder="Meet name *"
            disabled={meet.from_hub}
            value={detailsForm.name}
            onChange={e => setDetailsForm({ ...detailsForm, name: e.target.value })}
            className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none"
          />
          <div className="flex gap-2">
            <div className="flex-1">
              <p className="text-xs text-pool-400 mb-1">Start date</p>
              <input type="date" value={detailsForm.date} disabled={meet.from_hub}
                onChange={e => setDetailsForm({ ...detailsForm, date: e.target.value })}
                className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none" />
            </div>
            <div className="flex-1">
              <p className="text-xs text-pool-400 mb-1">End date</p>
              <input type="date" value={detailsForm.date_to} disabled={meet.from_hub}
                onChange={e => setDetailsForm({ ...detailsForm, date_to: e.target.value })}
                className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none" />
            </div>
          </div>
          <input
            placeholder="Location"
            disabled={meet.from_hub}
            value={detailsForm.location}
            onChange={e => setDetailsForm({ ...detailsForm, location: e.target.value })}
            className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none"
          />
          <div>
            <p className="text-xs text-pool-400 mb-1">Pool course</p>
            <div className="flex gap-2">
              <div className="flex rounded-xl overflow-hidden border border-pool-600 text-sm font-semibold flex-1">
                {['SCM', 'LCM'].map(c => (
                  <button key={c}
                    onClick={() => setDetailsForm({ ...detailsForm, course: detailsForm.course === c ? '' : c })}
                    className={`flex-1 py-2.5 ${detailsForm.course === c ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-400'}`}>
                    {c === 'SCM' ? 'SC' : 'LC'}
                  </button>
                ))}
              </div>
              <select value={detailsForm.level} disabled={meet.from_hub}
                onChange={e => setDetailsForm({ ...detailsForm, level: e.target.value })}
                className="flex-1 bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none">
                <option value="">Level</option>
                {Object.entries(LEVEL_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <select value={detailsForm.licence_level} onChange={e => setDetailsForm({ ...detailsForm, licence_level: e.target.value })}
                title="Swim England meet licence"
                className="w-28 bg-pool-700 rounded-lg px-2 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none">
                <option value="">Licence</option>
                {[1, 2, 3, 4].map(n => <option key={n} value={n}>Level {n}</option>)}
              </select>
            </div>
          </div>
          <div className="flex gap-2 items-center">
            <input type="time" value={detailsForm.warm_up_time}
              onChange={e => setDetailsForm({ ...detailsForm, warm_up_time: e.target.value })}
              className="w-32 bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none" />
            <span className="text-pool-400 text-sm">warm-up start</span>
          </div>
          <fieldset disabled={meet.from_hub} className="contents">
            <EntryRulePicker rule={detailsForm.entry_rule} note={detailsForm.entry_note}
              onChange={({ rule, note }) => setDetailsForm({ ...detailsForm, entry_rule: rule, entry_note: note })} />
          </fieldset>
          <textarea placeholder="Notes (optional)" value={detailsForm.notes} rows={2}
            onChange={e => setDetailsForm({ ...detailsForm, notes: e.target.value })}
            className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none resize-none" />
          <div className="flex gap-2">
            <button onClick={() => setEditingDetails(false)}
              className="flex-1 bg-pool-700 rounded-xl py-2.5 text-sm font-semibold text-pool-300">Cancel</button>
            <button onClick={saveDetails} disabled={savingDetails || !detailsForm.name.trim()}
              className="flex-1 bg-accent-600 text-on-accent disabled:opacity-40 rounded-xl py-2.5 text-sm font-semibold">
              {savingDetails ? 'Saving…' : 'Save details'}
            </button>
          </div>
        </div>
      )}

      {!editingDetails && <MeetResultsPanel meetId={id} meet={meet} />}
      {!editingDetails && <MeetRelaysPanel meetId={id} meet={meet} />}

      {meet.notes && !editingDetails && (
        <div className="bg-pool-800 rounded-xl p-4">
          <p className="text-xs text-pool-400 mb-1">Notes</p>
          <p className="text-sm text-pool-200">{meet.notes}</p>
        </div>
      )}

      {/* Persisted competition timetable */}
      <section className="bg-pool-800 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-pool-200">Competition timetable</h2>
            <p className="text-xs text-pool-500 mt-0.5">Used by season, taper and weekly planning.</p>
          </div>
          <button onClick={() => openTimetableForm()} className="text-xs text-accent-400 font-semibold">+ Add session</button>
        </div>

        {(meet.timetable || []).length === 0 && !showTimetableForm && (
          <p className="text-xs text-pool-500 py-2">No competition sessions saved yet. Add one manually or import the schedule below.</p>
        )}

        {(meet.timetable || []).map((session, index, all) => {
          const part = partOf(meet, session.date)
          const newPart = part && partOf(meet, all[index - 1]?.date)?.number !== part.number
          return (
          <div key={session.id} className="space-y-2">
          {newPart && (
            <p className="text-xs font-semibold text-accent-400 pt-1">
              {part.label} · {fmtDateRange(part.first, part.last)}
            </p>
          )}
          <div className="border border-pool-700 rounded-xl p-3 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-sm font-semibold text-pool-200">{session.name}</p>
                <p className="text-xs text-pool-400">
                  {session.date ? fmtDateRange(session.date) : 'Date TBC'}
                  {session.warm_up_time ? ` · warm-up ${session.warm_up_time}` : ''}
                  {session.start_time ? ` · start ${session.start_time}` : ''}
                </p>
              </div>
              <div className="flex gap-2">
                <button onClick={() => openTimetableForm(session)} className="text-xs text-accent-400">Edit</button>
                <button onClick={async () => {
                  if (!window.confirm(`Delete ${session.name}?`)) return
                  await api.deleteMeetSession(id, session.id)
                  load()
                }} className="text-xs text-red-400">Delete</button>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(session.events || []).map((event, idx) => (
                <span key={idx} className="text-xs bg-pool-700 rounded px-2 py-1 text-pool-300">
                  {typeof event === 'string' ? event : `${event.number ? `${event.number}. ` : ''}${event.name}${event.start_time ? ` · ${event.start_time}` : ''}`}
                </span>
              ))}
            </div>
            {session.notes && <p className="text-xs text-pool-500">{session.notes}</p>}
          </div>
          </div>
          )
        })}

        {showTimetableForm && (
          <div className="border border-accent-700/50 bg-pool-900/30 rounded-xl p-3 space-y-2">
            <input value={timetableForm.name} onChange={e => setTimetableForm(f => ({ ...f, name: e.target.value }))}
              placeholder="Session name, e.g. Saturday AM" className="w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600" />
            <div className="grid grid-cols-2 gap-2">
              <input type="date" value={timetableForm.date} onChange={e => setTimetableForm(f => ({ ...f, date: e.target.value }))}
                className="bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600" />
              <input type="time" value={timetableForm.warm_up_time} onChange={e => setTimetableForm(f => ({ ...f, warm_up_time: e.target.value }))}
                title="Warm-up time" className="bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600" />
              <input type="time" value={timetableForm.start_time} onChange={e => setTimetableForm(f => ({ ...f, start_time: e.target.value }))}
                title="Start time" className="bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600" />
              <input type="time" value={timetableForm.end_time} onChange={e => setTimetableForm(f => ({ ...f, end_time: e.target.value }))}
                title="End time" className="bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600" />
            </div>
            <textarea rows={6} value={timetableForm.events_text} onChange={e => setTimetableForm(f => ({ ...f, events_text: e.target.value }))}
              placeholder={'One event per line, e.g.\n1. 400 Freestyle\n5. 100 Backstroke @ 10:30'}
              className="w-full bg-pool-700 rounded-lg px-3 py-2 text-xs border border-pool-600 resize-y" />
            <textarea rows={2} value={timetableForm.notes} onChange={e => setTimetableForm(f => ({ ...f, notes: e.target.value }))}
              placeholder="Session notes" className="w-full bg-pool-700 rounded-lg px-3 py-2 text-xs border border-pool-600 resize-none" />
            <div className="flex gap-2">
              <button onClick={() => setShowTimetableForm(false)} className="flex-1 py-2 text-xs bg-pool-700 rounded-lg">Cancel</button>
              <button onClick={saveTimetableSession} disabled={timetableSaving || !timetableForm.name.trim()}
                className="flex-1 py-2 text-xs font-semibold bg-accent-600 text-on-accent rounded-lg disabled:opacity-40">
                {timetableSaving ? 'Saving…' : 'Save session'}
              </button>
            </div>
          </div>
        )}
      </section>

      <QualificationPanel meetId={Number(id)} />

      {/* Race Analysis */}
      <div className="bg-pool-800 rounded-xl p-4 space-y-3">
        {raceAnalysis ? (
          <>
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold text-accent-400 uppercase tracking-wide">Race Analysis</p>
              <button onClick={() => setRaceAnalysis(null)} className="text-xs text-pool-500 hover:text-pool-300">Clear</button>
            </div>
            <div className="text-xs text-pool-300 leading-relaxed space-y-1">
              {raceAnalysis.split('\n').map((line, i) => {
                if (line.startsWith('**') && line.endsWith('**')) {
                  return <p key={i} className="font-semibold text-pool-100 mt-3 first:mt-0">{line.replace(/\*\*/g, '')}</p>
                }
                if (line.startsWith('- ')) {
                  return <p key={i} className="pl-3 text-pool-300">{line}</p>
                }
                return line.trim() ? <p key={i}>{line}</p> : null
              })}
            </div>
          </>
        ) : (
          <button
            onClick={async () => {
              setAnalysingMeet(true)
              try {
                const r = await api.analyseMeetSkill({ meet_id: parseInt(id) })
                setRaceAnalysis(r.analysis)
              } catch (e) {
                setRaceAnalysis(`Error: ${e.message}`)
              }
              setAnalysingMeet(false)
            }}
            disabled={analysingMeet}
            className="w-full py-2.5 text-sm font-semibold bg-accent-600/80 rounded-xl disabled:opacity-40"
          >
            {analysingMeet ? 'Analysing…' : 'Race Analysis'}
          </button>
        )}
      </div>

      {/* Document extraction section */}
      <div className="bg-pool-800 rounded-xl p-4 space-y-4">
        <p className="text-sm font-semibold text-pool-200">Extract from documents</p>

        {/* Schedule extraction */}
        <div className="border border-pool-700 rounded-lg p-3 space-y-2">
          <p className="text-xs font-semibold text-pool-300">1. Extract Schedule</p>
          <div>
            <label htmlFor="schedule-input" className="text-xs text-pool-400 block mb-1">Schedule PDF or image</label>
            <input
              id="schedule-input"
              type="file"
              onChange={(e) => setScheduleFile(e.target.files?.[0] || null)}
              accept=".pdf,image/*"
              disabled={scheduleExtracted !== null}
              className="block w-full text-sm text-pool-400 border border-pool-600 rounded-lg p-2.5 bg-pool-700 cursor-pointer disabled:opacity-50"
            />
            {scheduleFile && <p className="text-xs text-accent-400 mt-1 truncate">{scheduleFile.name}</p>}
          </div>
          <button
            onClick={handleExtractSchedule}
            disabled={extractingSchedule || !scheduleFile || scheduleExtracted !== null}
            className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2 text-sm font-semibold"
          >
            {extractingSchedule ? 'Reading… a long schedule takes a minute or two' : scheduleExtracted ? '✓ Extracted' : 'Extract Schedule'}
          </button>
        </div>

        {/* Entries extraction */}
        <div className="border border-pool-700 rounded-lg p-3 space-y-2">
          <p className="text-xs font-semibold text-pool-300">2. Extract Entries</p>
          <div>
            <label htmlFor="entries-input" className="text-xs text-pool-400 block mb-1">Accepted entries PDF, image or saved web page</label>
            <input
              id="entries-input"
              type="file"
              onChange={(e) => setEntriesFile(e.target.files?.[0] || null)}
              accept=".pdf,image/*,.html,.htm,text/html"
              disabled={entriesExtracted !== null}
              className="block w-full text-sm text-pool-400 border border-pool-600 rounded-lg p-2.5 bg-pool-700 cursor-pointer disabled:opacity-50"
            />
            {entriesFile && <p className="text-xs text-accent-400 mt-1 truncate">{entriesFile.name}</p>}
          </div>
          <button
            onClick={handleExtractEntries}
            disabled={extractingEntries || !entriesFile || entriesExtracted !== null}
            className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2 text-sm font-semibold"
          >
            {extractingEntries ? 'Extracting…' : entriesExtracted ? '✓ Extracted' : 'Extract Entries'}
          </button>
          {entriesExtracted === null && (
            <div className="pt-1 space-y-2">
              <p className="text-[11px] text-pool-500 text-center">or paste the entries page</p>
              <p className="text-[11px] text-pool-500 leading-relaxed">
                Open the entries page (e.g. Gala Organiser), select all and copy, then paste below.
                A Gala Organiser page is read exactly — entry times, sessions and withdrawals included.
              </p>
              <textarea
                rows={2}
                value=""
                onChange={() => {}}
                onPaste={handlePasteEntries}
                placeholder={pastedEntries ? '✓ Page pasted — paste again to replace' : 'Tap and hold here, then Paste'}
                className={`w-full rounded-lg px-3 py-2 text-sm border focus:outline-none resize-none ${
                  pastedEntries
                    ? 'bg-emerald-900/20 border-emerald-700 placeholder:text-emerald-300'
                    : 'bg-pool-700 border-pool-600 focus:border-accent-500'
                }`}
              />
              <button
                onClick={handleExtractPastedEntries}
                disabled={extractingEntries || !pastedEntries}
                className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-lg py-2 text-sm font-semibold"
              >
                {extractingEntries ? 'Reading…' : 'Read Pasted Entries'}
              </button>
            </div>
          )}
        </div>

        {/* Review schedule extraction */}
        {scheduleExtracted && (
          <div className="bg-blue-900/20 border border-blue-800 rounded-lg p-3 space-y-2">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold text-blue-300">Schedule Events</p>
              <button
                onClick={() => setScheduleExtracted(null)}
                className="text-xs text-blue-400 hover:text-blue-300"
              >
                Clear
              </button>
            </div>
            {Object.keys(scheduleExtracted.by_date || {}).length > 0 ? (
              <div className="space-y-2">
                {Object.entries(scheduleExtracted.by_date).map(([date, events]) => (
                  <div key={date} className="bg-blue-900/30 rounded p-2">
                    <p className="text-xs text-blue-400 font-medium mb-1">{date}</p>
                    <div className="flex flex-wrap gap-1">
                      {events.map((ev) => (
                        <span key={ev} className="text-xs bg-blue-800 text-blue-200 rounded px-2 py-0.5">
                          {ev}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex flex-wrap gap-1">
                {scheduleExtracted.events.map((ev) => (
                  <span key={ev} className="text-xs bg-blue-800 text-blue-200 rounded px-2 py-0.5">
                    {ev}
                  </span>
                ))}
              </div>
            )}
            <button onClick={saveExtractedTimetable} disabled={timetableSaving}
              className="w-full bg-blue-700 hover:bg-blue-600 disabled:opacity-40 rounded-lg py-2 text-xs font-semibold">
              {timetableSaving ? 'Saving…' : 'Save as competition timetable'}
            </button>
          </div>
        )}

        {/* Review entries extraction */}
        {entriesExtracted && (
          <div className="bg-purple-900/20 border border-purple-800 rounded-lg p-3 space-y-2">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold text-purple-300">
                Swimmers ({Object.keys(entriesExtracted.swimmers).length})
              </p>
              <button
                onClick={() => setEntriesExtracted(null)}
                className="text-xs text-purple-400 hover:text-purple-300"
              >
                Clear
              </button>
            </div>
            <div className="space-y-1">
              {Object.entries(entriesExtracted.swimmers).map(([name, events]) => {
                const times = entriesExtracted.entry_times?.[name] || {}
                return (
                  <div key={name} className="bg-purple-900/30 rounded p-2 text-xs">
                    <p className="text-purple-200 font-medium">{name}</p>
                    <p className="text-purple-400 mt-0.5">
                      {events.map(event => times[event] ? `${event} (${times[event]})` : event).join(', ')}
                    </p>
                  </div>
                )
              })}
            </div>
            {entriesExtracted.source === 'galaorganiser' && Object.keys(entriesExtracted.swimmers).length === 0 && (
              <p className="text-xs text-yellow-400">
                None of your swimmers were found in these entries. Check the swimmers have their swimrankings ID saved,
                or that their names match.
              </p>
            )}
            {entriesExtracted.withdrawn?.length > 0 && (
              <p className="text-xs text-purple-400">
                Not swimming (withdrawn/refunded, left out):{' '}
                {entriesExtracted.withdrawn.map(item => `${item.name} ${item.event}`).join(', ')}
              </p>
            )}
            {entriesExtracted.other_swimmers > 0 && (
              <p className="text-[11px] text-purple-500">
                {entriesExtracted.other_swimmers} other swimmers at this gala aren&apos;t in the app — ignored.
              </p>
            )}
            {entriesExtracted.unmatched && entriesExtracted.unmatched.length > 0 && (
              <div>
                <p className="text-xs text-yellow-400 mt-2 mb-1">Unmatched entries:</p>
                {entriesExtracted.unmatched.map((entry, idx) => (
                  <div key={idx} className="bg-yellow-900/20 border border-yellow-800 rounded p-1.5 text-xs mb-1">
                    <p className="text-yellow-300 font-medium">{entry.name}</p>
                    <p className="text-yellow-400 text-xs">{entry.events.join(', ')}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Combine and assign */}
        {scheduleExtracted && entriesExtracted && (
          <button
            onClick={handleCombineAndAssign}
            disabled={combining}
            className="w-full bg-emerald-700 hover:bg-emerald-600 disabled:opacity-40 text-white rounded-lg py-3 text-sm font-semibold transition-colors"
          >
            {combining ? 'Assigning…' : '3. Combine & Auto-assign Swimmers'}
          </button>
        )}
      </div>

      {/* Swimmers section */}
      <div className="space-y-2">
        <div className="flex justify-between items-center">
          <h2 className="text-sm font-semibold text-pool-200">
            Swimmers ({meet.targets.length})
          </h2>
          {unassigned.length > 0 && (
            <button onClick={openAddSwimmer} className="text-xs text-accent-400 font-semibold">
              + Add swimmer
            </button>
          )}
        </div>

        {meet.targets.length === 0 ? (
          <div className="bg-pool-800 rounded-xl p-6 text-center">
            <p className="text-pool-400 text-sm">No swimmers assigned yet.</p>
            {unassigned.length > 0 && (
              <button onClick={openAddSwimmer} className="mt-3 bg-accent-600 text-on-accent rounded-xl px-4 py-2 text-sm font-semibold">
                Assign first swimmer
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-2">
            {meet.targets
              .sort((a, b) => (a.priority || 'Z').localeCompare(b.priority || 'Z'))
              .map(t => (
                <div key={t.id} className="bg-pool-800 rounded-xl p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="font-medium text-sm">{t.swimmer_name}</p>
                        {t.priority && (
                          <span className={`text-xs rounded px-2 py-0.5 font-bold ${PRIORITY_COLORS[t.priority] || 'bg-pool-700 text-pool-300'}`}>
                            {t.priority}
                          </span>
                        )}
                        {t.squad && <span className="text-xs text-pool-500">{t.squad}</span>}
                      </div>
                      {canEnter(t.swimmer_id).ok === false && (
                        <p className="text-xs text-amber-300 mt-1">Can&apos;t enter? {canEnter(t.swimmer_id).reason}</p>
                      )}
                      {t.events.length > 0 && (
                        <div className="flex flex-wrap gap-1 mt-2">
                          {t.events.map(ev => {
                            const part = (t.scheduled_entries || []).find(e => e.event === ev)?.part
                            return (
                            <span key={ev} className="text-xs bg-pool-700 rounded px-2.5 py-0.5 text-pool-200">
                              {ev}
                              {part && <span className="text-pool-400 ml-1" title={part}>· {shortPart(part)}</span>}
                              {t.target_times?.[ev] && (
                                <span className="text-accent-400 ml-1">{t.target_times[ev]}</span>
                              )}
                            </span>
                            )
                          })}
                        </div>
                      )}
                      {t.notes && <p className="text-xs text-pool-400 mt-1 italic">{t.notes}</p>}
                    </div>
                    <div className="flex gap-3 shrink-0">
                      <button onClick={() => openEditTarget(t)} className="text-xs text-pool-400">Edit</button>
                      <button onClick={() => removeTarget(t.id)} className="text-xs text-red-400">Remove</button>
                    </div>
                  </div>
                </div>
              ))
            }
          </div>
        )}
      </div>

      {/* The staff, led by the meet manager: entries, timetable, results */}
      {meet && (
        <AskTheStaff
          subject={{ meet_id: meet.id }}
          subjectLabel={meet.name}
          roles={['meets']}
          trigger="coach_question"
          onActed={load}
          placeholder="e.g. Ruby 1:02.45 in the 100 free heat, Leo 31.20 in the 50 fly - or who still needs entering?"
        />
      )}

      {/* Delete meet */}
      <button
        onClick={deleteMeet}
        disabled={deleting}
        className="w-full text-xs text-red-400 py-3 disabled:opacity-40"
      >
        {meet.from_hub ? 'Hide this meet (not for my squads)' : 'Delete meet'}
      </button>

      {/* Add/edit swimmer bottom sheet */}
      {showAddSwimmer && (
        <div className="fixed inset-0 bg-black/60 z-[70] flex items-end">
          <div className="w-full max-w-lg mx-auto bg-pool-800 rounded-t-2xl p-5 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center">
              <p className="font-semibold">{editingTarget ? 'Edit assignment' : 'Add swimmer'}</p>
              <button onClick={() => setShowAddSwimmer(false)} className="text-pool-400 text-xl">×</button>
            </div>

            {/* Swimmer picker (only for new) */}
            {!editingTarget && (
              <select
                value={assignForm.swimmer_id}
                onChange={e => setAssignForm({ ...assignForm, swimmer_id: e.target.value })}
                className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none"
              >
                <option value="">Select swimmer</option>
                {meet.entry_rule && meet.entry_rule !== 'open' ? (
                  [['Can enter', 0], ['You decide', 1], ['Can\u2019t enter', 2]].map(([label, i]) => pickOrder[i].length > 0 && (
                    <optgroup key={label} label={label}>
                      {pickOrder[i].map(s => {
                        const why = canEnter(s.id).reason
                        return <option key={s.id} value={s.id}>{s.name}{s.squad ? ` (${s.squad})` : ''}{why && i !== 1 ? ` · ${why}` : ''}</option>
                      })}
                    </optgroup>
                  ))
                ) : unassigned.map(s => (
                  <option key={s.id} value={s.id}>{s.name}{s.squad ? ` (${s.squad})` : ''}</option>
                ))}
              </select>
            )}
            {!editingTarget && assignForm.swimmer_id && canEnter(assignForm.swimmer_id).ok === false && (
              <p className="text-xs text-amber-300 -mt-2">
                {meet.entry_rule_label}: {canEnter(assignForm.swimmer_id).reason}. You can still add them.
              </p>
            )}

            {/* Priority */}
            <div>
              <p className="text-xs text-pool-400 mb-2">Meet priority for this swimmer</p>
              <div className="flex gap-2">
                {['A', 'B', 'C'].map(p => (
                  <button
                    key={p}
                    onClick={() => setAssignForm({ ...assignForm, priority: p })}
                    className={`flex-1 py-2.5 rounded-xl text-sm font-bold transition-colors ${
                      assignForm.priority === p
                        ? p === 'A' ? 'bg-emerald-700 text-white' : p === 'B' ? 'bg-blue-800 text-white' : 'bg-pool-600 text-pool-100'
                        : 'bg-pool-700 text-pool-400'
                    }`}
                  >
                    {p}{p === 'A' ? ' — Primary' : p === 'B' ? ' — Secondary' : ' — Participation'}
                  </button>
                ))}
              </div>
            </div>

            {/* Events */}
            <div>
              <p className="text-xs text-pool-400 mb-2">Events ({assignForm.events.length} selected)</p>
              <div className="flex flex-wrap gap-2">
                {SWIM_EVENTS.map(ev => (
                  <button
                    key={ev}
                    onClick={() => toggleEvent(ev)}
                    className={`text-sm rounded px-3 py-1.5 border transition-colors ${
                      assignForm.events.includes(ev)
                        ? 'bg-accent-600 border-accent-500 text-on-accent'
                        : 'bg-pool-700 border-pool-600 text-pool-300'
                    }`}
                  >
                    {ev}
                  </button>
                ))}
              </div>
            </div>

            {/* Target times (shown if events selected) */}
            {assignForm.events.length > 0 && (
              <div>
                <p className="text-xs text-pool-400 mb-2">Target times (optional)</p>
                <div className="space-y-2">
                  {assignForm.events.map(ev => (
                    <div key={ev} className="flex items-center gap-2">
                      <span className="text-sm text-pool-300 flex-1">{ev}</span>
                      <input
                        placeholder="e.g. 52.50"
                        value={assignForm.target_times?.[ev] || ''}
                        onChange={e => setAssignForm(f => ({
                          ...f,
                          target_times: { ...f.target_times, [ev]: e.target.value },
                        }))}
                        className="w-28 bg-pool-700 rounded-lg px-3 py-1.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none text-right"
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Notes */}
            <textarea
              placeholder="Notes for this swimmer at this meet (optional)"
              value={assignForm.notes}
              onChange={e => setAssignForm({ ...assignForm, notes: e.target.value })}
              rows={2}
              className="w-full bg-pool-700 rounded-lg px-3 py-2.5 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none resize-none"
            />

            <button
              onClick={saveAssignment}
              disabled={saving || (!editingTarget && !assignForm.swimmer_id) || assignForm.events.length === 0}
              className="w-full bg-accent-600 text-on-accent disabled:opacity-40 rounded-xl py-3 text-sm font-semibold"
            >
              {saving ? 'Saving…' : editingTarget ? 'Save changes' : 'Add to meet'}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
