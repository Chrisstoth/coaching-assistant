/* A set, sent to the LaneWatch stopwatch.

   The stopwatch runs a program of steps, each "reps × seconds", optionally
   repeated in rounds. A set here becomes one watch per route through it: a
   line written "@1:30/1:40" has a 1st and a 2nd time, and which one a watch
   follows is chosen line by line, so one group can be on the faster time for
   one line and the slower time for the next. A watch is a fixed route because
   clocks on different turnarounds drift apart: nobody can hop between them.

   The result is a small file the coach downloads (or shares to another phone)
   and imports in the stopwatch. Nothing passes through a server. */

import { displayTitle, fmtTime, isBlankLine, isNoteLine, isTalkLine, lineTiming, partTimings, perRep, plainDesc, groupName } from './core.js'

export const FILE_TYPE = 'lanewatch-set'
export const FILE_VERSION = 1
export const MAX_WATCHES = 6
const LABEL_MAX = 40

const swimLines = items => (items || []).filter(n => n.t === 'round' || (!isNoteLine(n) && !isBlankLine(n)))

// does this line (or any of its numbered lines) have a 2nd time that differs from its 1st?
function lineHasSecond(n){
  if (n.t !== 'line' || isTalkLine(n)) return false
  const differs = t => t && t.int2 != null && t.int2 !== t.int
  if (differs(lineTiming(n))) return true
  const pt = partTimings(n)
  return !!(pt && pt.parts.some(p => differs(p.eff)))
}

export function blockHasSecond(block){
  const walk = items => swimLines(items).some(n => (n.t === 'round' ? walk(n.items) : lineHasSecond(n)))
  return walk(block && block.items)
}

const short = text => { const t = String(text || '').replace(/\s+/g, ' ').trim(); return t.length > LABEL_MAX ? t.slice(0, LABEL_MAX - 1).trimEnd() + '…' : t }

// one line's time as the coach wrote it, for one lane: "1:30", "r20 ~1:20", "Rest 2:00"
function timeFor(t, hasDist, lane){
  if (t.int != null || t.int2 != null) { const v = lane === 2 && t.int2 != null ? t.int2 : (t.int ?? t.int2); return fmtTime(v) }
  if (t.est != null) return `~${fmtTime(t.est + (t.rest || 0))}`
  if (t.rest != null) return hasDist ? `r${t.rest}` : `Rest ${fmtTime(t.rest)}`
  return ''
}

/* The rows the export screen shows: every line once (a round's lines once,
   under a round heading), each with its 1st and 2nd time and whether there is
   a choice to make. */
export function setRows(block){
  const rows = []
  const walk = (items, depth) => {
    for (const n of swimLines(items)) {
      if (n.t === 'round') { rows.push({ id: n.id, round: true, depth, text: `${n.times || 0}×${n.note ? ' ' + n.note : ''}` }); walk(n.items, depth + 1); continue }
      const hd = !!n.dist
      if (isTalkLine(n)) { rows.push({ id: n.id, depth, text: `Talk ${fmtTime(+n.talk || 0)}`, t1: '', t2: '', choice: false }); continue }
      const t = lineTiming(n)
      const head = [n.dist ? (n.reps > 1 ? n.reps + 'x' : '') + n.dist : '', plainDesc(n.desc)].filter(Boolean).join(' ')
      rows.push({ id: n.id, depth, text: short(head) || 'Set', t1: timeFor(t, hd, 1), t2: timeFor(t, hd, 2), choice: lineHasSecond(n) })
    }
  }
  walk(block && block.items, 0)
  return rows
}

/* The reps one line puts on the clock for one lane, in the order they are swum.
   Numbered lines follow the builder's own rule (nodeStats): when the reps divide
   evenly each line covers reps ÷ lines, alternating if the set says "alt",
   otherwise in order; when they don't, one rep each and the rest follow line 1. */
function lineReps(n, lane){
  if (isTalkLine(n)) { const note = short(plainDesc(n.desc)); return [{ seconds: Math.round(+n.talk || 0), label: 'Talk', ...(note ? { note } : {}) }] }
  const reps = n.reps || 1, hd = !!n.dist
  const secs = t => { const r = perRep(t, hd); return Math.round(lane === 2 ? r.per2 : r.per) }
  const approx = t => t.int == null && t.est != null
  const dist = n.dist ? String(n.dist) : ''
  const named = text => short([dist, text].filter(Boolean).join(' ')) || (hd ? dist : 'Rest')
  const pt = partTimings(n)
  if (!pt) {
    const t = lineTiming(n), label = named(plainDesc(n.desc))
    return Array.from({ length: reps }, () => ({ seconds: secs(t), label, approx: approx(t) }))
  }
  const k = pt.parts.length, alt = /^alt/i.test(pt.rawPrefix || '')
  const prefix = alt ? '' : (pt.prefix || '')
  const partRep = p => ({ seconds: secs(p.eff), label: named([prefix, p.text].filter(Boolean).join(' ')), approx: approx(p.eff) })
  const out = []
  if (reps % k === 0) {
    const each = reps / k
    for (let i = 0; i < reps; i++) out.push(partRep(pt.parts[alt ? i % k : Math.floor(i / each)]))
  } else {
    for (let i = 0; i < reps; i++) out.push(i < k ? partRep(pt.parts[i]) : { seconds: secs(pt.first), label: named(prefix), approx: approx(pt.first) })
  }
  return out
}

/* One watch's program. route(lineId) says 1 or 2: which time that line runs on.
   Returns { rounds, steps: [{ reps, seconds, label, approx }], skipped: [text] }. */
export function buildProgram(block, route = () => 1){
  let items = swimLines(block && block.items)
  let rounds = 1
  // a block that is one round all through runs as that many rounds of its inside
  if (items.length === 1 && items[0].t === 'round' && (items[0].times || 0) > 0) { rounds = items[0].times; items = swimLines(items[0].items) }

  const reps = [], skipped = []
  const walk = list => {
    for (const n of list) {
      if (n.t === 'round') { for (let i = 0; i < (n.times || 0); i++) walk(swimLines(n.items)); continue }
      const lane = route(n.id) === 2 ? 2 : 1
      for (const r of lineReps(n, lane)) {
        if (r.seconds > 0) reps.push(r)
        else { const why = short(plainDesc(n.desc) || (n.dist ? `${n.reps > 1 ? n.reps + 'x' : ''}${n.dist}` : 'A line')); if (!skipped.includes(why)) skipped.push(why) }
      }
    }
  }
  walk(items)
  // talk is on the clock wherever it falls: a talk before the first swim counts
  // down to the first send-off, so the watch starts when the coach starts talking

  const steps = []
  for (const r of reps) {
    const last = steps[steps.length - 1]
    if (last && r.label !== 'Talk' && last.seconds === r.seconds && last.label === r.label && !!last.approx === !!r.approx) last.reps++
    else steps.push({ reps: 1, seconds: r.seconds, label: r.label, ...(r.note ? { note: r.note } : {}), ...(r.approx ? { approx: true } : {}) })
  }
  return { rounds, steps, skipped }
}

// a step as the watch's helper shows it: "4×100 Free @1:30", "Rest 1:00", "Talk 2:00 · turns", "4×100 Pull @~1:40"
export function stepText(s){
  const t = fmtTime(s.seconds)
  if ((s.label === 'Rest' || s.label === 'Talk') && s.reps === 1) return `${s.label} ${t}${s.note ? ' · ' + s.note : ''}`
  return `${s.reps}×${s.label ? s.label + ' ' : ''}@${s.approx ? '~' : ''}${t}`
}

export const programSeconds = p => p.rounds * p.steps.reduce((a, s) => a + s.reps * s.seconds, 0)

/* The watches the export screen starts with. No 2nd times: one watch.
   2nd times: one on every 1st time and one on every 2nd, named after the
   block's two groups when it has exactly two, as the plan's lanes usually are. */
export function defaultWatches(session, block, groupId){
  const ids = (block.groups && block.groups.length ? block.groups : (session.groups || []).map(g => g.id))
  const names = ids.map(id => groupName(session, id)).filter(Boolean)
  if (!blockHasSecond(block)) {
    const name = (groupId && groupName(session, groupId)) || (names.length === 1 ? names[0] : '') || block.name || 'Set'
    return [{ name, lane: {}, all: 1 }]
  }
  const [a, b] = names.length === 2 ? names : ['1st times', '2nd times']
  return [{ name: a, lane: {}, all: 1 }, { name: b, lane: {}, all: 2 }]
}

// a watch on screen: { name, all: 1|2, lane: { lineId: 1|2 } } — lane overrides all for one line
export const routeOf = w => id => (w.lane[id] || w.all || 1)

export function watchFile(session, block, watches){
  const title = displayTitle(session)
  return {
    type: FILE_TYPE,
    version: FILE_VERSION,
    name: block.name || 'Set',
    from: [title, session.date].filter(Boolean).join(' · '),
    made: new Date().toISOString(),
    watches: watches.slice(0, MAX_WATCHES).map(w => {
      const p = buildProgram(block, routeOf(w))
      return { name: short(w.name) || 'Watch', rounds: p.rounds, steps: p.steps.map(s => ({ ...s, dir: 'down' })) }
    }).filter(w => w.steps.length),
  }
}

export function fileName(block){
  const base = String(block.name || 'set').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'set'
  return `${base}.lanewatch.json`
}

