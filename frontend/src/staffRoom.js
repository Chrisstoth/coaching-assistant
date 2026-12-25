// How the coaching staff are shown. Kept free of React so the threading and
// ordering rules can be tested directly.

// Colours come from the validated series palette. Identity never rests on colour
// alone: every voice also carries its title and initials.
// Each has a first name too, matching the server's roster (staff_room.py), so
// the coach comes to know them - by name, face and voice.
export const STAFF_STYLES = {
  physiologist: { name: 'Fiona', title: 'Physiologist', initials: 'Ph', colour: '#0d9488' },
  analyst: { name: 'Tom', title: 'Performance Analyst', initials: 'PA', colour: '#3b82f6' },
  planner: { name: 'Graham', title: 'Periodisation Planner', initials: 'PP', colour: '#ea580c' },
  manager: { name: 'Erin', title: 'Swimmer Manager', initials: 'SM', colour: '#db2777' },
  meets: { name: 'Rhys', title: 'Meet Manager', initials: 'MM', colour: '#65a30d' },
  sessions: { name: 'Jess', title: 'Session Writer', initials: 'SW', colour: '#9333ea' },
  land: { name: 'Marcus', title: 'Land Training Adviser', initials: 'LT', colour: '#a16207' },
}

export const STAFF_ORDER = ['physiologist', 'analyst', 'planner', 'manager', 'meets', 'sessions', 'land']

// What each one is for, shown when the coach picks who to ask.
export const STAFF_COVERS = {
  physiologist: 'Training load, energy systems, recovery, injury and illness',
  analyst: 'Times, splits, PBs, targets and qualifying',
  planner: 'The season, blocks, weeks, peaks and tapers',
  manager: 'Attendance, groups, welfare and the swimmer as a person',
  meets: 'Galas: entries, schedules and results',
  sessions: 'Writing and changing sessions',
  land: 'Gym and other land training, from swimmers who share it',
}

// Tick or untick someone, keeping the staff's usual order.
export function toggleStaff(picked, role) {
  const wanted = new Set(picked)
  if (wanted.has(role)) wanted.delete(role)
  else wanted.add(role)
  return STAFF_ORDER.filter(key => wanted.has(key))
}

// A disagreement put to the coach. Not a member of staff, so never in
// STAFF_ORDER: nobody can be asked to "speak" as the chair.
export const DECISION_STYLE = { title: 'Your call', initials: '?', colour: '#eab308' }

// Who leads a conversation with the coach, such as the profile interview. Not a
// specialist, so never in STAFF_ORDER, but heard and shown like one.
export const INTERVIEWER_STYLE = { name: 'Sam', title: 'Interviewer', initials: 'In', colour: '#64748b' }

export function staffStyle(role) {
  if (role === 'chair') return DECISION_STYLE
  if (role === 'interviewer') return INTERVIEWER_STYLE
  return STAFF_STYLES[role] || { title: role || 'Staff', initials: '?', colour: '#7f858c' }
}

// "Fiona · Physiologist", or just the title for anyone without a name.
export function staffLabel(role) {
  const style = staffStyle(role)
  return style.name ? `${style.name} · ${style.title}` : style.title
}

// How a decision card reads once the coach has made the call.
export function decisionSummary(note) {
  if (!note || note.kind !== 'decision') return ''
  if (note.decision) return `Your call: ${note.decision}`
  const sides = (note.options || []).map(o => o.title || staffStyle(o.role).title)
  return sides.length ? `Waiting for you: ${sides.join(' or ')}` : 'Waiting for you'
}

// Group notes into threads: each top-level note with every reply beneath it,
// however deep, in the order they were written. A reply whose parent is not in
// the list stands on its own rather than disappearing.
export function threadNotes(notes) {
  const byId = new Map(notes.map(n => [n.id, n]))
  const rootOf = (note) => {
    let current = note
    const seen = new Set()
    while (current.parent_id && byId.has(current.parent_id) && !seen.has(current.id)) {
      seen.add(current.id)
      current = byId.get(current.parent_id)
    }
    return current
  }
  const threads = new Map()
  for (const note of [...notes].sort((a, b) => a.id - b.id)) {
    const root = rootOf(note)
    if (!threads.has(root.id)) threads.set(root.id, { note: root, replies: [] })
    if (root.id !== note.id) threads.get(root.id).replies.push(note)
  }
  return [...threads.values()]
}

function timeOf(value) {
  if (!value) return Number.POSITIVE_INFINITY   // not yet saved: it happened just now
  const t = Date.parse(value)
  return Number.isNaN(t) ? Number.POSITIVE_INFINITY : t
}

// Chat messages and staff threads on one timeline, so a staff point appears
// straight after the exchange that prompted it.
export function mergeConversation(messages, notes) {
  const items = [
    ...messages.map((m, i) => ({ type: 'message', at: timeOf(m.created_at), order: i, message: m })),
    ...threadNotes(notes).map((t, i) => ({ type: 'staff', at: timeOf(t.note.created_at), order: i, thread: t })),
  ]
  return items.sort((a, b) => {
    if (a.at !== b.at) return a.at - b.at
    if (a.type !== b.type) return a.type === 'message' ? -1 : 1
    return a.order - b.order
  })
}

// What the staff are told a planning draft contains.
export function draftTopic(view) {
  if (!view) return ''
  const lines = [view.heading + (view.title ? `: ${view.title}` : '')]
  if (view.note) lines.push(view.note)
  for (const item of view.items.slice(0, 12)) {
    lines.push(`- ${item.title}${item.detail ? ` (${item.detail})` : ''}${item.body ? `: ${item.body}` : ''}`)
  }
  return lines.join('\n')
}

// What the staff are told a session draft contains, so they can chip in on
// the actual sets rather than the idea of them.
export function sessionTopic(result, coachText) {
  const plan = result?.parsed
  if (!plan) return ''
  const head = [`Session draft: ${plan.title || 'Untitled'}`]
  if (plan.energy_focus) head.push(`${plan.energy_focus} focus`)
  if (plan.total_volume_m) head.push(plan.total_volume_m)
  const lines = [head.join(', ')]
  if (coachText) lines.push(`The coach asked for: ${coachText}`)
  if (plan.warm_up) lines.push(`Warm up: ${plan.warm_up}`)
  for (const [num, group] of Object.entries(plan.groups || {})) {
    const sets = (Array.isArray(group?.sets) ? group.sets : [group?.sets]).filter(Boolean)
    lines.push(`Group ${num}${group?.label ? ` (${group.label})` : ''}: ${sets.join('; ')}`)
  }
  if (plan.cool_down) lines.push(`Cool down: ${plan.cool_down}`)
  if (result.plan_alignment) lines.push(`How it fits the plan: ${result.plan_alignment}`)
  const mods = (result.per_swimmer || []).filter(row => row.name && row.note).slice(0, 12)
  if (mods.length) {
    lines.push('Per swimmer: ' + mods.map(row => `${row.name}${row.suggested_group ? ` (G${row.suggested_group})` : ''}: ${row.note}`).join('; '))
  }
  return lines.join('\n').slice(0, 5800)
}

// A staff point, or the coach's call, turned into a revision request.
export function workInText(note) {
  if (!note) return ''
  if (note.kind === 'decision' && note.decision) return `I've decided: ${note.decision}. Work this into the session.`
  return `The ${staffStyle(note.role).title} says: ${note.message} Work this into the session.`
}

// The main chat, where the staff answer the coach. Each reply carries the cards
// and colleague answers it produced (its note_ids), drawn under it; anything
// the rest of the staff said afterwards joins the timeline by time.
export function chatTimeline(messages, notes) {
  const owner = new Map()
  for (const m of messages) for (const id of m.note_ids || []) owner.set(id, m.id)
  const own = new Map()
  const loose = []
  for (const t of threadNotes(notes)) {
    const messageId = owner.get(t.note.id)
    if (messageId === undefined) loose.push(t.note, ...t.replies)
    else own.set(messageId, [...(own.get(messageId) || []), t.note, ...t.replies])
  }
  return mergeConversation(messages, loose).map(item => (
    item.type === 'message' ? { ...item, own: own.get(item.message.id) || [] } : item
  ))
}

// What the rest of the staff are told after one of them has answered.
export function replyTopic(coachText, speaker, reply) {
  return `Coach: ${coachText}\n\n${staffLabel(speaker)} replied: ${String(reply || '').slice(0, 1500)}`
}
