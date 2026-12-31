import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, whenAwake } from '../api'
import { clubHubCheck, visitorEntry } from '../clubHubLinks'
import VisitorPicker from '../components/VisitorPicker'
import VoiceInput from '../components/VoiceInput'
import RegisterSavedOverlay from '../components/RegisterSavedOverlay'
import RegisterTalk from '../components/RegisterTalk'
import { applyRegisterTalk, buildVocabulary, namesPrompt, resolveHeard } from '../registerTalk'
import ClubOrganiserSignIn from '../components/ClubOrganiserSignIn'
import { applyClubOrganiser, autoReadPlan, differenceWords, importWords } from '../clubOrganiserImport'
import { localDateKey } from '../sessionProximity'
import { useSessionPresentation, useLevelWords } from '../components/SessionPresentationProvider'

// Names the spoken register has been taught, kept on the phone for when there's no signal.
const ALIAS_CACHE = 'lanewatch_register_aliases'
const cachedAliases = () => {
  try { return JSON.parse(localStorage.getItem(ALIAS_CACHE) || '[]') } catch { return [] }
}
const cacheAliases = (list) => {
  try { localStorage.setItem(ALIAS_CACHE, JSON.stringify(list)) } catch { /* private mode: fine */ }
}

// One tap on the register: how a swimmer went, for the staff to learn from.
const RESPONSES = [
  { key: 'good', label: 'Good', on: 'bg-green-600 text-white' },
  { key: 'flat', label: 'Flat', on: 'bg-amber-600 text-white' },
  { key: 'ill', label: 'Ill', on: 'bg-red-700 text-white' },
  { key: 'injured', label: 'Injured', on: 'bg-red-700 text-white' },
]

function SessionWatchpoints({ notes }) {
  const [open, setOpen] = useState(false)
  if (notes.length === 0) return null
  return (
    <div className="bg-amber-900/15 border-b border-amber-800/35">
      <button type="button" onClick={() => setOpen(value => !value)} className="w-full flex items-center justify-between gap-3 px-3 py-2.5 text-left" aria-expanded={open}>
        <div>
          <p className="text-xs font-semibold text-amber-200">Session watchpoints</p>
          <p className="text-[11px] text-pool-500 mt-0.5">{notes.length} active coaching note{notes.length === 1 ? '' : 's'} for this date</p>
        </div>
        <span className={`text-pool-500 transition-transform ${open ? 'rotate-180' : ''}`}>⌄</span>
      </button>
      {open && (
        <div className="border-t border-amber-800/25 divide-y divide-amber-800/20 px-3">
          {notes.map(note => (
            <div key={note.id} className="py-2.5">
              <p className="text-xs font-semibold text-amber-200">{note.swimmer_names?.join(', ') || 'Squad'} · {note.title}</p>
              <p className="text-xs text-pool-300 whitespace-pre-line leading-relaxed mt-1">{note.body}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function SessionDose({ analysis }) {
  const { energy } = useSessionPresentation()
  if (!analysis) return null
  const breakdowns = Object.values(analysis.group_breakdowns || {})
  const zones = breakdowns[0]?.zones || {}
  return (
    <div className="bg-teal-900/15 border-b border-teal-800/35 px-3 py-2.5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-teal-200">Estimated session dose</p>
          <p className="text-[11px] text-pool-400 mt-0.5">{analysis.primary_emphasis || 'Energy emphasis estimated from the imported set'} · {analysis.density || 'unclear'} density</p>
        </div>
        <span className="text-[9px] uppercase text-teal-300 shrink-0">AI estimate</span>
      </div>
      <div className="flex flex-wrap gap-1 mt-2">
        {Object.entries(zones).filter(([, value]) => Number(value) > 0).map(([zone, value]) => (
          <span key={zone} className="text-[9px] rounded bg-pool-800 px-2 py-0.5 text-pool-300">{energy(zone).label} {Number(value).toLocaleString()}m</span>
        ))}
      </div>
    </div>
  )
}

function PredictionCard({ prediction }) {
  if (!prediction || typeof prediction !== 'object') return null
  return (
    <div className="bg-teal-900/15 border border-teal-700/35 rounded-lg p-3 space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[10px] uppercase tracking-wide font-semibold text-teal-300">AI prediction · not an observation</p>
        {prediction.selected_because && (
          <span className="text-[10px] text-pool-500 shrink-0">{prediction.selected_because}</span>
        )}
      </div>
      {prediction.predicted_response && <p className="text-xs text-pool-300">{prediction.predicted_response}</p>}
      {prediction.watch_question && (
        <div className="border-t border-teal-800/40 pt-2 mt-2">
          <p className={`text-xs font-semibold ${
            prediction.priority >= 3 ? 'text-red-300'
              : prediction.priority === 2 ? 'text-amber-200' : 'text-pool-300'
          }`}>
            {prediction.priority >= 3 ? 'Worth a close look' : 'Question for you'}
          </p>
          <p className="text-xs text-pool-200 mt-1">{prediction.watch_question}</p>
          {prediction.watch_reason && <p className="text-[11px] text-pool-500 mt-1">{prediction.watch_reason}</p>}
        </div>
      )}
    </div>
  )
}

function AssessmentCard({ assessment }) {
  if (!assessment) return null
  if (typeof assessment === 'string') return <div className="bg-pool-700 rounded-lg p-3 text-xs text-pool-300 leading-relaxed">{assessment}</div>
  return (
    <div className="bg-pool-700 rounded-lg p-3 text-xs text-pool-300 leading-relaxed space-y-1.5">
      <p className="text-pool-400 font-medium">Post-session interpretation</p>
      {assessment.observed_response && <p>{assessment.observed_response}</p>}
      {assessment.prediction_comparison && <p><span className="text-pool-500">Prediction · </span>{assessment.prediction_comparison}</p>}
      {assessment.fatigue_and_recovery && <p><span className="text-pool-500">Recovery · </span>{assessment.fatigue_and_recovery}</p>}
      {assessment.next_session_action && <p className="text-teal-200"><span className="text-pool-500">Next session · </span>{assessment.next_session_action}</p>}
    </div>
  )
}

export default function Register() {
  const lw = useLevelWords()
  const { id } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [session, setSession] = useState(null)
  const [entries, setEntries] = useState([])
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(null) // null | synced | queued
  const [expandedId, setExpandedId] = useState(null)
  const [watchFor, setWatchFor] = useState(null)   // the swimmer whose watch points are showing
  const [groupCount, setGroupCount] = useState(null)
  const [editingGroupCount, setEditingGroupCount] = useState(false)
  const [groupCountPending, setGroupCountPending] = useState(false)
  const [sessionNotes, setSessionNotes] = useState([])
  const [loaded, setLoaded] = useState(false)
  const [draftDirty, setDraftDirty] = useState(false)
  const [draftRevision, setDraftRevision] = useState(null)
  const [prefilled, setPrefilled] = useState(false)
  const [savedHere, setSavedHere] = useState(false)   // a register was saved in this app before it opened
  const [loadState, setLoadState] = useState('loading') // loading | waking | failed
  const [loadAttempt, setLoadAttempt] = useState(0)
  // Taking the register by talking: what was said, re-read over the register
  // as it stood when talking began. Swimmers tapped meanwhile keep the tap.
  const [talking, setTalking] = useState(false)
  // Visitors come from the club hub's list, once this app is paired with it.
  const [hubInUse, setHubInUse] = useState(false)
  useEffect(() => {
    api.getClubHubStatus().then(st => setHubInUse(Boolean(st?.configured && st.links?.length))).catch(() => setHubInUse(false))
  }, [])
  const addVisitor = (swimmer) => {
    setSubmitted(null)
    setDraftDirty(true)
    setEntries(prev => prev.some(e => e.swimmer_id === swimmer.swimmer_id)
      ? prev.map(e => (e.swimmer_id === swimmer.swimmer_id ? { ...e, attended: true } : e))
      : [...prev, visitorEntry(swimmer)])
  }
  const [talkText, setTalkText] = useState('')
  const [talkResult, setTalkResult] = useState(null)
  const [talkUnnamedOut, setTalkUnnamedOut] = useState(true)
  const talkBase = useRef(null)
  const talkTouched = useRef(new Set())
  const [talkAliases, setTalkAliases] = useState(cachedAliases)
  const [talkSuggestions, setTalkSuggestions] = useState({}) // heard (lower case) -> { id, name }
  const [talkTidying, setTalkTidying] = useState(false)
  const talkAsked = useRef(new Set())
  useEffect(() => {
    api.getRegisterAliases().then(list => { setTalkAliases(list); cacheAliases(list) }).catch(() => {})
  }, [])

  const draftKey = `lanewatch_register_draft:${id}`
  // Opened from the session page: go back there when done, otherwise to Today.
  const fromSession = location.state?.from === 'session' && location.key !== 'default'
  const leave = () => (fromSession ? navigate(-1) : navigate('/', { replace: true }))

  useEffect(() => {
    let cancelled = false
    setLoadState('loading')
    // The club hub first (a few seconds at most), so the register has today's squad.
    whenAwake(() => clubHubCheck(api.checkClubHub).then(() => Promise.all([
      api.getSession(id),
      api.getRegister(id),
      api.getCoachingNotes().catch(() => []),
    ])), { onWaking: () => { if (!cancelled) setLoadState('waking') } }).then(([sess, reg, notes]) => {
      if (cancelled) return
      setSession(sess)
      setSessionNotes(notes.filter(note => note.date_from <= sess.date && note.date_to >= sess.date))
      const inferredGroupCount = sess.register_group_count ?? (
        sess.groups?.length || Object.keys(sess.planned_content || {}).length || null
      )
      setGroupCount(inferredGroupCount)
      // A register not taken yet starts with everyone expected marked in:
      // the coach only taps the ones who aren't there.
      const fresh = reg.length > 0 && reg.every(r => r.attended == null)
      const expectedOf = r => Boolean(r.usual_for_slot || r.group_planned != null)
      setPrefilled(fresh)
      setSavedHere(reg.length > 0 && !fresh)
      const serverEntries = reg.map((r) => ({
        swimmer_id: r.swimmer_id,
        swimmer_name: r.swimmer_name,
        squad: r.squad,
        visitor: Boolean(r.visitor),
        expected: expectedOf(r),
        attended: r.attended ?? (fresh && expectedOf(r) && !r.exception_reason),
        normally_attends: r.usual_for_slot ?? false,
        exception_reason: r.exception_reason ?? null,
        availability: r.availability ?? null,
        group_planned: r.group_planned ?? null,
        sub_group_planned: r.sub_group_planned ?? null,
        group_done: r.group_done ?? (
          inferredGroupCount === 1
            ? 1
            : inferredGroupCount > 1 && r.group_planned <= inferredGroupCount
              ? r.group_planned
              : null
        ),
        sub_group_done: r.sub_group_done ?? null,
        coach_observation: r.coach_observation ?? '',
        response: r.response ?? null,
        ai_characterisation: r.ai_characterisation ?? null,
        ai_expected_response: r.ai_expected_response ?? null,
      }))
      let draft = null
      try {
        draft = JSON.parse(localStorage.getItem(draftKey) || 'null')
      } catch {
        localStorage.removeItem(draftKey)
      }
      if (draft?.revision && draft.revision === sess.register_revision) {
        localStorage.removeItem(draftKey)
        draft = null
      }
      if (Array.isArray(draft?.entries)) {
        const draftById = Object.fromEntries(draft.entries.map(entry => [entry.swimmer_id, entry]))
        setEntries(serverEntries.map(entry => draftById[entry.swimmer_id] ? { ...entry, ...draftById[entry.swimmer_id] } : entry))
        setDraftDirty(true)
        setDraftRevision(draft.revision || null)
        if (draft.group_count) {
          setGroupCount(draft.group_count)
          setGroupCountPending(draft.group_count !== sess.register_group_count)
        }
      } else {
        setEntries(serverEntries)
      }
      setLoaded(true)
    }).catch(() => {
      if (!cancelled) setLoadState('failed')
    })
    return () => { cancelled = true }
  }, [draftKey, id, loadAttempt])

  useEffect(() => {
    if (!loaded || !draftDirty) return
    localStorage.setItem(draftKey, JSON.stringify({
      entries,
      group_count: groupCount,
      revision: draftRevision,
      updated_at: new Date().toISOString(),
    }))
  }, [draftDirty, draftKey, draftRevision, entries, groupCount, loaded])

  useEffect(() => {
    // A completed session offers a debrief, so don't navigate out from under it.
    if (!submitted || submitted.queued || submitted.complete) return undefined
    const returnHome = window.setTimeout(leave, 1400)
    return () => window.clearTimeout(returnHome)
  }, [navigate, submitted]) // eslint-disable-line react-hooks/exhaustive-deps

  const update = (swimmerId, field, value) => {
    if (talkBase.current) talkTouched.current.add(swimmerId)
    setSubmitted(null)
    setDraftDirty(true)
    setEntries((prev) =>
      prev.map((e) => (e.swimmer_id === swimmerId ? { ...e, [field]: value } : e))
    )
  }

  const markAllPresent = () => {
    setSubmitted(null)
    setDraftDirty(true)
    setEntries((prev) => prev.map((e) => ({
      ...e,
      attended: e.exception_reason ? e.attended : true,
    })))
  }

  const toggleAttendance = (entry) => {
    const attended = !entry.attended
    update(entry.swimmer_id, 'attended', attended)

    if (attended && groupCount > 1) {
      setExpandedId(entry.swimmer_id)
    } else if (!attended && expandedId === entry.swimmer_id) {
      setExpandedId(null)
    }
  }

  const chooseGroupCount = (count) => {
    setGroupCount(count)
    setEditingGroupCount(false)
    setSubmitted(null)
    setDraftDirty(true)
    setEntries(prev => prev.map(entry => ({
      ...entry,
      group_done: count === 1
        ? 1
        : entry.group_done && entry.group_done <= count
          ? entry.group_done
          : entry.group_planned && entry.group_planned <= count
            ? entry.group_planned
            : null,
      sub_group_done: count === 1 ? null : entry.sub_group_done,
    })))
    setGroupCountPending(true)
  }

  // ---- Taking the register by talking ----
  const sessionGroups = session?.groups || []
  // The session's own groups (named in the Session Builder), as the register shows them.
  const talkGroupNumbers = sessionGroups.length > 1 && (!groupCount || groupCount === sessionGroups.length)
    ? sessionGroups.map(g => g.group_number)
    : groupCount > 1 ? Array.from({ length: groupCount }, (_, i) => i + 1) : []
  // Groups only count when the session has more than one programme (or will, once one is named).
  const talkUseGroups = groupCount > 1 || (!groupCount && sessionGroups.length > 1)
  const talkVocab = () => buildVocabulary({
    swimmers: entries.map(e => ({ id: e.swimmer_id, name: e.swimmer_name, excused: Boolean(e.exception_reason) })),
    groups: talkGroupNumbers.map(n => {
      const g = sessionGroups.find(x => x.group_number === n)
      return { number: n, label: (g?.description || '').trim() || `Group ${n}`, subs: g?.sub_groups?.length > 1 ? g.sub_groups.map(sg => sg.label) : [] }
    }),
    aliases: talkAliases,
  })

  const runTalk = (text, unnamedOut = talkUnnamedOut) => {
    setTalkText(text)
    if (!talkBase.current) return
    const result = applyRegisterTalk(text, talkVocab(), talkBase.current, { unnamedOut, useGroups: talkUseGroups })
    setTalkResult(result)
    setSubmitted(null)
    setDraftDirty(true)
    setEntries(prev => result.entries.map(entry => (
      talkTouched.current.has(entry.swimmer_id) ? prev.find(p => p.swimmer_id === entry.swimmer_id) || entry : entry
    )))
    if (result.mentionedGroups && talkUseGroups && !groupCount) {
      setGroupCount(talkGroupNumbers.length)
      setGroupCountPending(true)
    }
  }
  const startTalk = (text = '') => {
    talkBase.current = entries
    talkTouched.current = new Set()
    setTalking(true)
    setExpandedId(null)
    if (text) runTalk(text)
    else { setTalkText(''); setTalkResult(null) }
  }
  // The coach said who a word was: put the name in, and remember it for next
  // time (not for a real name two swimmers share, like "Ben").
  const pickTalk = (heard, swimmerId) => {
    const entry = entries.find(e => e.swimmer_id === swimmerId)
    if (!entry) return talkText
    const vocab = talkVocab()
    const key = heard.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
    const realName = vocab.people.some(p => p.parts.join(' ') === key || p.parts.includes(key))
    if (!realName && key) {
      setTalkAliases(prev => {
        const list = [...prev.filter(a => a.heard !== key), { heard: key, swimmer_id: swimmerId }]
        cacheAliases(list)
        return list
      })
      api.saveRegisterAlias(heard, swimmerId).catch(() => {})
    }
    return resolveHeard(talkText, heard, entry.swimmer_name, vocab)
  }
  // Words still unplaced: ask the quick model who they might be (once each).
  const tidyTalk = async () => {
    if (!talkResult) return
    const words = [...talkResult.unknown, ...talkResult.unsure.filter(u => u.kind === 'near').map(u => u.heard)]
      .filter(word => !talkAsked.current.has(word.toLowerCase()))
    if (!words.length) return
    words.forEach(word => talkAsked.current.add(word.toLowerCase()))
    setTalkTidying(true)
    try {
      const reply = await api.tidyRegisterTalk({
        words,
        transcript: talkText,
        swimmers: entries.map(e => ({ id: e.swimmer_id, name: e.swimmer_name })),
      })
      setTalkSuggestions(prev => {
        const next = { ...prev }
        for (const match of reply.matches || []) {
          const entry = entries.find(e => e.swimmer_id === match.swimmer_id)
          if (entry) next[match.heard.toLowerCase()] = { id: entry.swimmer_id, name: entry.swimmer_name }
        }
        return next
      })
    } catch {
      words.forEach(word => talkAsked.current.delete(word.toLowerCase()))
    } finally {
      setTalkTidying(false)
    }
  }
  const undoTalk = () => {
    if (talkBase.current) setEntries(talkBase.current)
    talkTouched.current = new Set()
    setTalkText('')
    setTalkResult(null)
  }
  const closeTalk = () => {
    setTalking(false)
    talkBase.current = null
    setTalkResult(null)
  }

  // Asked for from the chat ("take the register… everyone's in except Ben"):
  // open talking, with anything already said about who's here applied.
  const talkFromChat = useRef(location.state?.talk ? (location.state.say || '') : null)
  useEffect(() => {
    if (!loaded || talkFromChat.current == null) return
    const said = talkFromChat.current
    talkFromChat.current = null
    const result = applyRegisterTalk(said, talkVocab(), entries, { unnamedOut: talkUnnamedOut, useGroups: talkUseGroups })
    startTalk(result.heard.length || result.bulk.length ? said : '')
  }, [loaded]) // eslint-disable-line react-hooks/exhaustive-deps

  // The register may already be taken on Club Organiser, the club's attendance master: the
  // club hub sends its registers there too. When the register opens it reads Club Organiser
  // by itself: a register not saved here starts from what is ticked there, and one saved here
  // only says if Club Organiser now differs. Nothing is saved until the coach saves, Undo puts
  // back what was here, and a register half taken on this phone is never overwritten.
  // The button stays for reading again by hand; with no login it asks for one there and then.
  const [importing, setImporting] = useState(false)
  const [imported, setImported] = useState(null)   // { lines, before, wasDirty } or { error }
  const [coOffer, setCoOffer] = useState(null)     // { lines, read }: differs from what is here
  const latest = useRef(null)      // reading takes a few seconds, and the coach may tap meanwhile
  latest.current = { entries, groupCount, draftDirty, talking }
  const applyFromClubOrganiser = (read) => {
    const now = latest.current
    const result = applyClubOrganiser(now.entries, read, now.groupCount)
    setImported({ lines: importWords(result), before: result.nobody ? null : now.entries, wasDirty: now.draftDirty })
    setCoOffer(null)
    if (!result.nobody) {
      setSubmitted(null)
      setPrefilled(false)
      setDraftDirty(true)
      setEntries(result.entries)
    }
  }
  // mode: 'manual' (the button), or the plan from autoReadPlan ('fill' / 'compare').
  const importRegister = async (mode = 'manual') => {
    setImporting(true)
    setImported(null)
    setCoOffer(null)
    try {
      const read = await whenAwake(() => api.readClubOrganiserRegister(id, mode !== 'manual'), { attempts: 2 })
      const now = latest.current
      if (mode === 'manual') { applyFromClubOrganiser(read); return }
      const result = applyClubOrganiser(now.entries, read, now.groupCount)
      if (result.nobody) return                       // nothing taken there yet: say nothing
      // Saved here, or the coach started tapping while it read: offer it, never overwrite.
      if (mode === 'compare' || now.draftDirty || now.talking) {
        const lines = differenceWords(result)
        if (lines) setCoOffer({ lines, read })
        return
      }
      applyFromClubOrganiser(read)
    } catch (err) {
      // Read by itself: stay quiet (no login yet, no paired slot...). The button is still there.
      if (mode === 'manual') setImported({ error: err.message, signIn: err.status === 428 })
    } finally {
      setImporting(false)
    }
  }
  const undoImport = () => {
    setEntries(imported.before)
    if (!imported.wasDirty) { setDraftDirty(false); localStorage.removeItem(draftKey) }
    setImported(null)
  }
  // Asked for from the session page: read it straight away, once, as if the button was
  // pressed. Otherwise read by itself as the register opens. Not over a register half filled
  // in here (a reload, say), nor when it opened to be taken by talking.
  const importAsked = useRef(Boolean(location.state?.importRegister))
  const autoSkip = useRef(Boolean(location.state?.talk))
  useEffect(() => {
    if (!loaded) return
    if (importAsked.current) {
      importAsked.current = false
      if (!draftDirty) importRegister()
      return
    }
    if (autoSkip.current) return
    const plan = autoReadPlan({ session, saved: savedHere, dirty: draftDirty, today: localDateKey() })
    if (plan) importRegister(plan)
  }, [loaded]) // eslint-disable-line react-hooks/exhaustive-deps
  const canReadClubOrganiser = Boolean(session?.date && session.date <= localDateKey()
    && !['cancelled', 'dismissed'].includes(session.status))

  // Was the session swum as written? The staff learn from what was actually swum.
  const [asSwum, setAsSwum] = useState(null)
  useEffect(() => { if (session) setAsSwum(session.as_swum || null) }, [session?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (runAI = true, sessionComplete = true) => {
    setSubmitting(true)
    try {
      const revision = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`
      const clientSavedAt = new Date().toISOString()
      const payload = {
        entries: entries.map(({ swimmer_id, attended, group_planned, sub_group_planned, group_done, sub_group_done, coach_observation, response }) => ({
          swimmer_id,
          attended,
          group_planned: group_planned ?? null,
          sub_group_planned: sub_group_planned ?? null,
          group_done: attended ? group_done : null,
          sub_group_done: attended ? sub_group_done : null,
          coach_observation: attended ? coach_observation : null,
          response: attended ? response : null,
        })),
        as_swum: asSwum,
        run_ai: runAI,
        session_complete: sessionComplete,
        revision,
        client_saved_at: clientSavedAt,
        register_group_count: groupCount,
      }
      localStorage.setItem(draftKey, JSON.stringify({
        entries,
        group_count: groupCount,
        revision,
        updated_at: clientSavedAt,
      }))
      setDraftRevision(revision)
      const results = await api.submitRegister(id, payload)
      if (results?.queued) {
        setSubmitted({ queued: true, complete: sessionComplete, operation: null })
        return
      }
      if (results?.stale_ignored) {
        alert('A newer register save is already on the server. Reloading that version now.')
        window.location.reload()
        return
      }
      // Update AI characterisations
      const savedEntries = results.entries || results
      const aiMap = Object.fromEntries(savedEntries.map((r) => [r.swimmer_id, r.ai_characterisation]))
      const predictionMap = Object.fromEntries(savedEntries.map((r) => [r.swimmer_id, r.ai_expected_response]))
      setEntries((prev) =>
        prev.map((e) => ({
          ...e,
          ai_characterisation: aiMap[e.swimmer_id] ?? e.ai_characterisation,
          ai_expected_response: predictionMap[e.swimmer_id] ?? e.ai_expected_response,
        }))
      )
      localStorage.removeItem(draftKey)
      setImported(null)
      setDraftDirty(false)
      setDraftRevision(null)
      setGroupCountPending(false)
      setSession(previous => ({
        ...previous,
        status: results.session_status || previous.status,
        register_group_count: groupCount,
      }))
      setSubmitted({ queued: false, complete: sessionComplete, operation: results.ai_operation, clubOrganiser: results.club_organiser || null })
    } catch (e) {
      alert(`Error: ${e.message}`)
    } finally {
      setSubmitting(false)
    }
  }

  const presentCount = entries.filter((e) => e.attended).length
  const excusedCount = entries.filter((e) => !e.attended && e.exception_reason).length
  const watchedSwimmerIds = new Set([
    ...sessionNotes.flatMap(note => note.swimmer_ids || []),
    ...entries.filter(entry => entry.ai_expected_response?.watch_question).map(entry => entry.swimmer_id),
  ])
  // Watchpoints are answered in the debrief now, so this is a reminder of what
  // to talk about rather than a prompt for a note on this screen.
  // Ordered by the priority the prediction already carries (3 = high concern),
  // so the three names shown are the three worth watching rather than whichever
  // swimmers happen to come first in the register.
  const openWatchpoints = entries
    .filter(entry => entry.attended && watchedSwimmerIds.has(entry.swimmer_id))
    .slice()
    .sort((a, b) => (b.ai_expected_response?.priority || 0) - (a.ai_expected_response?.priority || 0))
  const watchpointNames = openWatchpoints.slice(0, 3).map(entry => entry.swimmer_name).join(', ')
  const additionalWatchpointCount = Math.max(0, openWatchpoints.length - 3)

  // Build lookup: group_number -> sub_group labels available
  const subGroupsByGroup = {}
  for (const g of (session?.groups || [])) {
    if (g.sub_groups?.length > 1) {
      subGroupsByGroup[g.group_number] = g.sub_groups.map((sg) => sg.label)
    }
  }
  const plannedGroupNumbers = (session?.groups || []).map(group => group.group_number)
  // A Session Builder session names its groups (e.g. "Group 1 Girls"); older ones are G1, G2…
  const groupLabel = n => ((session?.groups || []).find(g => g.group_number === n)?.description || '').trim() || `G${n}`
  const groupNumbers = groupCount > 1
    ? (plannedGroupNumbers.length === groupCount
        ? plannedGroupNumbers
        : Array.from({ length: groupCount }, (_, index) => index + 1))
    : []

  if (loaded && entries.length === 0) {
    return <div className="p-4 text-pool-400">No swimmers are on this session's register yet.</div>
  }
  if (!loaded || !session) {
    if (loadState === 'failed') {
      return (
        <div className="p-4 space-y-3">
          <p className="text-sm text-pool-200">Couldn't reach the server to open this register.</p>
          <p className="text-xs text-pool-500">Check you have signal, then try again.</p>
          <button type="button" onClick={() => setLoadAttempt(value => value + 1)}
            className="bg-accent-600 text-on-accent rounded-xl px-4 py-2.5 text-sm font-semibold">
            Try again
          </button>
        </div>
      )
    }
    return (
      <div className="p-4 text-pool-400">
        {loadState === 'waking' ? 'Waking the server. This can take up to a minute…' : 'Loading register...'}
      </div>
    )
  }

  return (
    <div className="flex flex-col min-h-screen">
      {submitted && (
        <RegisterSavedOverlay
          queued={submitted.queued}
          complete={submitted.complete}
          operation={submitted.operation}
          clubOrganiser={submitted.clubOrganiser}
          sessionId={id}
          onClose={() => setSubmitted(null)}
          onHome={leave}
          backTo={fromSession ? 'session' : 'Today'}
          onDebrief={() => navigate(`/debrief?session=${id}`, { replace: true })}
        />
      )}

      {/* Header */}
      <div className="bg-pool-800 px-4 pt-4 pb-3 sticky top-0 z-10">
        <div className="flex items-center gap-3 mb-2">
          <button
            type="button"
            onClick={() => {
              if (location.key && location.key !== 'default') navigate(-1)
              else navigate(`/sessions/${id}`, { replace: true })
            }}
            aria-label="Go back"
            className="text-pool-400 text-2xl"
          >‹</button>
          <div className="flex-1">
            <div className="flex items-center gap-2">
              <h1 className="text-base font-bold">{session.title || 'Register'}</h1>
              {session.cycle_code && <span className="text-[10px] font-semibold text-teal-300 bg-teal-900/35 border border-teal-700/40 rounded px-1.5 py-0.5">{session.cycle_code}</span>}
            </div>
            <p className="text-pool-400 text-xs">
              {session.date} · {entries.length} swimmers · {presentCount} present{excusedCount > 0 ? ` · ${excusedCount} excused` : ''}
            </p>
          </div>
          <button
            onClick={markAllPresent}
            className="text-xs text-accent-400 font-medium"
          >
            All present
          </button>
          {!talking && (
            <button
              type="button"
              onClick={() => startTalk()}
              className="flex items-center gap-1 text-xs font-semibold bg-accent-600 text-on-accent rounded-lg px-2.5 py-1.5"
            >
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" strokeWidth={1.8} stroke="currentColor" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 18.75a6 6 0 0 0 6-6v-1.5m-6 7.5a6 6 0 0 1-6-6v-1.5m6 7.5v3.75m-3.75 0h7.5M12 15.75a3 3 0 0 1-3-3V4.5a3 3 0 1 1 6 0v8.25a3 3 0 0 1-3 3Z" />
              </svg>
              Talk
            </button>
          )}
        </div>
      </div>

      <SessionDose analysis={session.energy_analysis} />

      {/* Session group setup */}
      <div className={`px-3 py-2.5 border-b ${groupCount && !editingGroupCount ? 'bg-pool-800/60 border-pool-700' : 'bg-amber-900/15 border-amber-800/40'}`}>
        {groupCount && !editingGroupCount ? (
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] uppercase tracking-wide font-semibold text-pool-500">Session format</p>
              <p className="text-sm text-pool-200 mt-0.5">
                {groupCount === 1 ? `Whole ${lw.squad} · everyone did the same session` : `${groupCount} training ${lw.groups}`}
              </p>
              {groupCountPending && <p className="text-[10px] text-amber-300 mt-0.5">Will sync with the register save</p>}
            </div>
            <button onClick={() => setEditingGroupCount(true)} className="text-xs text-accent-400 px-2 py-2">Change</button>
          </div>
        ) : (
          <div>
            <p className="text-xs font-semibold text-amber-200">How many different programmes are being done?</p>
            <p className="text-[11px] text-pool-400 mt-0.5">Choose one before saving the register. You can change it later.</p>
            <div className="grid grid-cols-3 gap-2 mt-2">
              {[
                [1, 'Everyone together'],
                [2, '2 groups'],
                [3, '3 groups'],
              ].map(([count, label]) => (
                <button
                  key={count}
                  onClick={() => chooseGroupCount(count)}
                  className={`rounded-lg border px-2 py-2 text-xs font-semibold ${groupCount === count ? 'bg-accent-700 border-accent-500 text-on-accent' : 'bg-pool-700 border-pool-600 text-pool-300'}`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <SessionWatchpoints notes={sessionNotes} />

      {watchFor != null && (() => {
        const entry = entries.find(e => e.swimmer_id === watchFor)
        const notes = sessionNotes.filter(n => (n.swimmer_ids || []).includes(watchFor))
        const pred = entry?.ai_expected_response
        return (
          <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 p-3" onClick={() => setWatchFor(null)}>
            <div role="dialog" aria-label="Watch points" onClick={e => e.stopPropagation()}
              className="w-full max-w-md max-h-[80vh] overflow-y-auto bg-pool-800 border border-pool-600 rounded-xl p-4 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] uppercase tracking-wider font-semibold text-amber-300">Watch points</p>
                  <p className="text-base font-semibold text-pool-100">{entry?.swimmer_name}</p>
                </div>
                <button type="button" onClick={() => setWatchFor(null)} className="text-sm text-pool-300 px-2 py-1" aria-label="Close">✕</button>
              </div>
              {notes.map(note => (
                <div key={note.id} className="border-t border-pool-700 pt-2.5">
                  <p className="text-xs font-semibold text-amber-200">{note.title}</p>
                  <p className="text-sm text-pool-200 whitespace-pre-line leading-relaxed mt-1">{note.body}</p>
                </div>
              ))}
              {pred?.watch_question && <PredictionCard prediction={pred} />}
              {notes.length === 0 && !pred?.watch_question && <p className="text-sm text-pool-400">No detail was saved for this watch point.</p>}
            </div>
          </div>
        )
      })()}

      {talking && (
        <RegisterTalk
          text={talkText}
          onText={runTalk}
          result={talkResult}
          unnamedOut={talkUnnamedOut}
          onUnnamedOut={value => { setTalkUnnamedOut(value); runTalk(talkText, value) }}
          pick={pickTalk}
          swimmers={entries.map(e => ({ id: e.swimmer_id, name: e.swimmer_name })).sort((a, b) => a.name.localeCompare(b.name))}
          suggestions={talkSuggestions}
          tidying={talkTidying}
          onTidy={tidyTalk}
          onUndo={undoTalk}
          onClose={closeTalk}
          prompt={namesPrompt(talkVocab())}
          useGroups={talkUseGroups}
        />
      )}

      {(canReadClubOrganiser || importing || imported) && !talking && (
        <div className="mx-3 mt-3 rounded-lg bg-pool-800 border border-pool-700 px-3 py-2.5 space-y-1.5">
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-pool-300">{importing ? 'Reading Club Organiser…' : 'Already taken on Club Organiser?'}</p>
            <button type="button" onClick={() => importRegister()} disabled={importing || submitting}
              className="shrink-0 rounded-lg bg-pool-700 px-3 py-2 text-xs font-semibold text-pool-100 disabled:opacity-50">
              {imported?.lines ? 'Import again' : 'Import register'}
            </button>
          </div>
          <div role="status" className="space-y-1">
            {imported?.lines?.map((line, i) => <p key={line} className={`text-xs ${i ? 'text-pool-300' : 'font-semibold text-pool-100'}`}>{line}</p>)}
            {imported?.error && !imported.signIn && (
              <p className="text-xs text-red-300">{imported.error}{' '}
                <Link to="/settings/club-organiser" className="underline">Club Organiser settings</Link>
              </p>
            )}
          </div>
          {imported?.signIn && (
            <div className="space-y-3 border-t border-pool-700 pt-2.5">
              <p className="text-sm font-semibold text-pool-100" role="alert">{imported.error}</p>
              <ClubOrganiserSignIn label="Sign in and import" onDone={() => importRegister()} />
            </div>
          )}
          {imported?.before && <button type="button" onClick={undoImport} className="py-1 text-xs font-semibold text-accent-400">Undo the import</button>}
          {coOffer && (
            <div className="space-y-1.5 border-t border-pool-700 pt-2" role="status">
              {coOffer.lines.map((line, i) => <p key={line} className={`text-xs ${i ? 'text-pool-300' : 'font-semibold text-pool-100'}`}>{line}</p>)}
              <div className="flex gap-2">
                <button type="button" onClick={() => applyFromClubOrganiser(coOffer.read)} disabled={submitting}
                  className="rounded-lg bg-pool-700 px-3 py-2 text-xs font-semibold text-pool-100 disabled:opacity-50">
                  Use Club Organiser&apos;s
                </button>
                <button type="button" onClick={() => setCoOffer(null)} className="px-2 py-2 text-xs font-semibold text-pool-300">
                  Keep this one
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {prefilled && !talking && (
        <p className="mx-3 mt-3 rounded-lg bg-teal-900/30 border border-teal-700/40 px-3 py-2 text-xs text-teal-200">
          Everyone expected is marked in. Tap anyone who isn't here, and anyone else who came.
        </p>
      )}

      {session?.extra_session && !talking && (
        <p className="mx-3 mt-3 rounded-lg bg-accent-900/30 border border-accent-700/40 px-3 py-2 text-xs text-pool-200">
          <b className="text-pool-100">Extra session{session.audience_label ? ` · ${session.audience_label}` : ''}.</b>{' '}
          The swimmers it was for are already marked in. Missing it doesn't count against anyone&apos;s attendance.
        </p>
      )}

      {/* Entries: who's expected first, then the rest of the squad */}
      <div className="flex-1">
        {(entries.some(e => e.expected) && entries.some(e => !e.expected)
          ? [['Expected', entries.filter(e => e.expected)], [session?.extra_session ? 'Not part of this session' : 'Not expected today', entries.filter(e => !e.expected)]]
          : [['', entries]]
        ).map(([title, list]) => (
          <div key={title || 'all'}>
            {title && <p className="px-3 pt-4 pb-1 text-[11px] uppercase tracking-wide font-semibold text-pool-500">{title} · {list.length}</p>}
            <div className="divide-y divide-pool-700">
        {list.map((entry) => (
          <div key={entry.swimmer_id} className="px-3 py-2.5">
            {/* Row: name + attended toggle */}
            <div className="flex items-center justify-between gap-2">
              <button
                onClick={() => setExpandedId(expandedId === entry.swimmer_id ? null : entry.swimmer_id)}
                className="flex-1 min-w-0 text-left py-0.5"
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <p className={`font-medium text-sm truncate ${entry.attended ? 'text-pool-100' : 'text-pool-400'}`}>
                    {entry.swimmer_name}
                  </p>
                  {entry.normally_attends && <span className="text-[10px] text-teal-300 bg-teal-900/30 rounded px-1.5 py-0.5 shrink-0">Usual</span>}
                  {entry.visitor && <span className="text-[10px] text-sky-300 bg-sky-900/30 rounded px-1.5 py-0.5 shrink-0">Visitor{entry.squad ? ` · ${entry.squad}` : ''}</span>}
                  {entry.exception_reason && (
                    <span className="text-[10px] text-amber-300 bg-amber-900/30 rounded px-1.5 py-0.5 shrink-0">
                      {entry.availability?.label || entry.exception_reason.replace('_', ' ')}
                    </span>
                  )}
                  {watchedSwimmerIds.has(entry.swimmer_id) && (
                    <span role="button" tabIndex={0} aria-label={`Watch points for ${entry.swimmer_name}`}
                      onClick={e => { e.stopPropagation(); setWatchFor(entry.swimmer_id) }}
                      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); setWatchFor(entry.swimmer_id) } }}
                      className="text-[10px] text-amber-200 bg-amber-900/30 border border-amber-700/40 rounded px-1.5 py-0.5 shrink-0 cursor-pointer">Watch</span>
                  )}
                </div>
                <p className="text-[11px] text-pool-500 truncate mt-0.5">
                  {groupCount === 1
                    ? `Whole ${lw.squad} session`
                    : entry.group_done
                    ? `${groupLabel(entry.group_done)}${entry.sub_group_done || ''}`
                    : entry.group_planned
                      ? `Planned ${groupLabel(entry.group_planned)}${entry.sub_group_planned || ''}`
                      : entry.attended ? 'Tap to set group or add a note' : 'Not marked present'}
                  {entry.availability?.detail ? ` · ${entry.availability.detail}` : ''}
                </p>
              </button>

              <button
                onClick={() => toggleAttendance(entry)}
                aria-pressed={entry.attended}
                className={`min-w-16 min-h-11 rounded-lg px-4 py-2.5 text-sm font-semibold transition-colors ${
                  entry.attended
                    ? 'bg-green-600 text-white'
                    : 'bg-pool-700 text-pool-400'
                }`}
              >
                {entry.attended ? 'In' : 'Out'}
              </button>
            </div>

            {/* Expanded: group + observation */}
            {entry.attended && expandedId === entry.swimmer_id && (
              <div className="space-y-2 mt-2 pl-1">
                {/* Group selector */}
                {groupCount > 1 && (
                  <div>
                    <p className="text-[11px] font-medium text-pool-400 mb-1.5">Which group is this swimmer in?</p>
                    <div className="flex gap-2 flex-wrap">
                      {groupNumbers.map((g) => (
                        <button
                          key={g}
                          onClick={() => update(entry.swimmer_id, 'group_done', g)}
                          className={`flex-1 rounded-lg py-2 text-sm font-semibold transition-colors ${
                            entry.group_done === g
                              ? 'bg-accent-600 text-on-accent'
                              : 'bg-pool-700 text-pool-400'
                          }`}
                        >
                          <span className="block truncate px-1">{groupLabel(g)}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {/* Sub-group selector — only shown when the selected group has multiple sub-groups */}
                {groupCount > 1 && entry.group_done && subGroupsByGroup[entry.group_done] && (
                  <div className="flex gap-2">
                    {subGroupsByGroup[entry.group_done].map((label) => (
                      <button
                        key={label}
                        onClick={() => update(entry.swimmer_id, 'sub_group_done', label)}
                        className={`flex-1 rounded-lg py-1.5 text-xs font-semibold transition-colors ${
                          entry.sub_group_done === label
                            ? 'bg-accent-700 text-on-accent'
                            : 'bg-pool-700 text-pool-500'
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                )}

                {/* How they went: one tap, for the staff */}
                <div>
                  <p className="text-[11px] font-medium text-pool-400 mb-1.5">How did they go?</p>
                  <div className="flex gap-1.5">
                    {RESPONSES.map(r => (
                      <button
                        key={r.key}
                        onClick={() => update(entry.swimmer_id, 'response', entry.response === r.key ? null : r.key)}
                        className={`flex-1 rounded-lg py-1.5 text-xs font-semibold transition-colors ${entry.response === r.key ? r.on : 'bg-pool-700 text-pool-400'}`}
                      >
                        {r.label}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Observation */}
                <PredictionCard prediction={entry.ai_expected_response} />
                <VoiceInput
                  onTranscript={(t) => update(entry.swimmer_id, 'coach_observation', t)}
                  placeholder="Attendance note (optional) — late, pre-pool, out early…"
                />

                {/* AI characterisation */}
                <AssessmentCard assessment={entry.ai_characterisation} />
              </div>
            )}
          </div>
        ))}
            </div>
          </div>
        ))}
        {hubInUse && !talking && (
          <div className="border-t border-pool-700">
            <VisitorPicker onAdd={addVisitor} presentIds={new Set(entries.map(e => e.swimmer_id))} />
          </div>
        )}
      </div>

      {/* Submit */}
      <div className="p-4 bg-pool-800 border-t border-pool-700 space-y-2 safe-bottom">
        {openWatchpoints.length > 0 && (
          <p className="text-amber-300 text-xs text-center">
            Watchpoints open for {watchpointNames}{additionalWatchpointCount ? ` and ${additionalWatchpointCount} more` : ''} — cover {openWatchpoints.length === 1 ? 'it' : 'them'} in the debrief after you save.
          </p>
        )}
        <div className="bg-pool-800 rounded-xl p-3 space-y-2">
          <p className="text-xs font-semibold text-pool-200">Was it swum as written?</p>
          <div className="flex gap-2">
            {[['as_written', 'As written'], ['changed', 'Changed on deck']].map(([key, label]) => (
              <button
                key={key}
                onClick={() => setAsSwum(asSwum?.status === key ? null : { status: key, note: asSwum?.note || '' })}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold ${asSwum?.status === key ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-400'}`}
              >
                {label}
              </button>
            ))}
          </div>
          {asSwum?.status === 'changed' && (
            <textarea
              value={asSwum.note || ''}
              onChange={e => setAsSwum({ status: 'changed', note: e.target.value })}
              placeholder="What changed? e.g. main set cut to 3 rounds, Girls swam the Boys' kick set"
              rows={2}
              className="w-full bg-pool-700 border border-pool-600 rounded-lg px-3 py-2 text-xs text-pool-100"
            />
          )}
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => submit(true, false)}
            disabled={submitting || importing || !groupCount}
            className="flex-1 bg-pool-700 rounded-xl py-3 text-sm font-semibold disabled:opacity-40"
          >
            {submitting ? 'Saving…' : session.status === 'completed' ? 'Update attendance' : 'Save attendance'}
          </button>
          <button
            onClick={() => submit(true, true)}
            disabled={submitting || importing || !groupCount}
            className="flex-1 bg-accent-600 text-on-accent rounded-xl py-3 text-sm font-semibold disabled:opacity-40"
          >
            {!groupCount ? 'Choose session groups first' : submitting ? 'Saving…' : session.status === 'completed' ? 'Reassess observations' : 'Finish + assess'}
          </button>
        </div>
      </div>
    </div>
  )
}
