// Talk mode in the chat: the coach speaks, the staff answer aloud, and the
// cards they put up are read out to be agreed by voice.
//
// What counts as "yes" is deliberately narrow: a short answer that is plainly
// yes, with no "not" or "don't" in it. Anything longer or unclear is treated
// as the coach carrying on talking, and the card stays on the screen.

import { staffStyle } from './staffRoom.js'

// Made only of these: "yes", "yeah do it", "yes do both please".
const YES = /^(?:(?:yes|yeah|yep|yup|ok|okay|sure|go ahead|go on|go for it|go|do it|do that|do them|do both|do all of them|do all|all of them|both|confirm|confirmed|please do|sounds good|perfect|lovely|crack on|please|thanks|then|mate)(?: |$))+$/
const NO = /^(no|nope|nah|not yet|not now|leave it|leave them|leave it there|hold on|hang on|wait|cancel|stop|don'?t|no thanks|no thank you)( please| thanks| then| mate)*$/

function said(text) {
  return String(text || '').toLowerCase().replace(/[^a-z' ]+/g, ' ').replace(/\s+/g, ' ').trim()
}

// "yes", "no", or null when it is not a plain answer to the card.
export function voiceAnswer(text) {
  const words = said(text)
  if (!words || words.split(' ').length > 6) return null
  if (NO.test(words)) return 'no'
  if (/\b(not|don'?t|no|wait)\b/.test(words)) return null
  // "thanks" on its own is not a yes.
  const fillerOnly = /^(?:(?:please|thanks|then|mate)(?: |$))+$/.test(words)
  return YES.test(words) && !fillerOnly ? 'yes' : null
}

// Looked at on the screen first, never done from a heard "yes": a session to
// write in, and a move that waited for a tick (one that swaps two sessions or
// takes a register with it - a clean move has already happened).
const LOOK_FIRST = new Set(['write_session', 'move_session'])

// Cards that can be agreed by voice: all of them, or none if any is to be
// looked at first (they are agreed together, in order).
export function voiceCards(notes) {
  const waiting = (notes || []).filter(n => n.proposed_action && n.action_status === 'proposed')
    .sort((a, b) => a.id - b.id)
  const lookFirst = waiting.some(n => LOOK_FIRST.has(n.proposed_action.type))
  return { waiting, lookFirst, agree: lookFirst ? [] : waiting }
}

function firstLine(note) {
  const line = (note.proposed_action.summary || [])[0] || note.proposed_action.label || ''
  return String(line).replace(/\s+/g, ' ').trim().slice(0, 160).replace(/[.;:]$/, '')
}

// "Tue 15 Dec 17:30 (Silver 1)" from a write-it-in card's first line.
export function sessionWhere(note) {
  const line = firstLine(note)
  // The title follows ": " - the time's own colon has no space after it.
  const match = line.match(/^Write into (.+?)(?::\s|$)/)
  return match ? match[1].replace(/\s*\([^)]*\)\s*$/, '').trim() : ''
}

// What is read out once the staff have finished, or '' when there are no cards.
// `announced`: sessions whose card has been read out already. While the coach
// reads a session out, Jess puts the whole session to date on a new card after
// every part; saying "Jess has a card" each time would hold the coach up.
export function cardsLine(notes, announced = new Set()) {
  const { waiting, lookFirst } = voiceCards(notes)
  if (!waiting.length) return ''
  const sessions = waiting.filter(n => n.proposed_action.type === 'write_session')
  if (sessions.length === waiting.length && sessions.every(n => announced.has(sessionWhere(n)))) return ''
  const roles = [...new Set(waiting.map(n => n.role))]
  const who = roles.length === 1 ? staffStyle(roles[0]).name : 'The staff'
  if (lookFirst) {
    const session = waiting.find(n => n.proposed_action.type === 'write_session')
    // Say which session it is for, and that it is not in yet: "done" here
    // would send the coach looking for a session that was never written.
    const where = session ? sessionWhere(session) : ''
    return `${who} ${roles.length === 1 ? 'has' : 'have'} ${waiting.length === 1 ? 'a card' : `${waiting.length} cards`} `
      + `to look at on the screen before ${waiting.length === 1 ? "it's" : "they're"} done.`
      + (session ? ` The session is for ${where || 'the day on the card'}, and it isn't written in until you tap Write it in.` : '')
  }
  if (waiting.length === 1) {
    return `${who} has a card: ${firstLine(waiting[0])}. Say "do it", or "not yet".`
  }
  const lines = waiting.map(firstLine).join('; ')
  return `${who} ${roles.length === 1 ? 'has' : 'have'} ${waiting.length} changes: ${lines}. `
    + 'Say "do it" for all of them, or "not yet".'
}

// A reply as it is read out: no markdown, and no bare symbols.
export function spokenText(text) {
  return String(text || '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[*_`#>|]/g, '')
    .replace(/^\s*[-•]\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim()
}
