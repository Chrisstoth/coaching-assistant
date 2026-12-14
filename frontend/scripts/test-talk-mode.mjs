import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const { voiceAnswer, voiceCards, cardsLine, spokenText, sessionWhere } = await import('../src/talkMode.js')

// --- a plain yes agrees; anything else is the coach carrying on ------------
for (const yes of ['Yes', 'yeah do it', 'Do it.', 'Yes, do both please', 'go ahead', 'OK', 'crack on']) {
  assert.equal(voiceAnswer(yes), 'yes', yes)
}
for (const no of ['No', 'not yet', 'Leave it.', 'hang on', 'no thanks']) {
  assert.equal(voiceAnswer(no), 'no', no)
}
for (const neither of [
  "don't do it", 'yes but not the second one', 'do it for Thursday instead', 'thanks',
  'yeah and can you also move the other one to the morning', '', 'what time is it on',
]) {
  assert.equal(voiceAnswer(neither), null, `"${neither}" must not count as an answer`)
}

// --- which cards a heard "yes" may agree to -------------------------------
const card = (id, type, role = 'sessions', status = 'proposed') => ({
  id, role, action_status: status,
  proposed_action: { type, label: 'Do it', summary: [`Change ${id}.`, 'More detail'] },
})
const ready = card(2, 'mark_ready')
const note = card(1, 'add_coaching_note')
assert.deepEqual(voiceCards([ready, note]).agree.map(n => n.id), [1, 2], 'agreed in the order they were put up')
assert.deepEqual(voiceCards([card(3, 'write_session'), ready]).agree, [], 'a session is looked at first')
assert.deepEqual(voiceCards([card(4, 'move_session')]).agree, [], 'a move that waited is looked at first')
assert.deepEqual(voiceCards([card(5, 'mark_ready', 'sessions', 'applied')]).waiting, [], 'done ones are not read out')
assert.deepEqual(voiceCards([{ id: 6, role: 'analyst', message: 'A point' }]).waiting, [], 'a plain note is no card')

// --- what is read out --------------------------------------------------------
assert.equal(cardsLine([]), '')
assert.match(cardsLine([ready]), /^Jess has a card: Change 2\. Say "do it", or "not yet"\.$/)
assert.match(cardsLine([note, ready]), /Jess has 2 changes: Change 1; Change 2\. Say "do it" for all of them/)
assert.match(cardsLine([card(3, 'write_session')]), /look at on the screen.*isn't written in until you tap Write it in/)
// It says which session the draft is for, so the coach knows where to look.
const draft = { ...card(7, 'write_session'),
  proposed_action: { type: 'write_session', label: 'Write it in', summary: ['Write into Tue 15 Dec 17:30 (Silver 1): Aerobic', 'x'] } }
assert.equal(sessionWhere(draft), 'Tue 15 Dec 17:30')
assert.match(cardsLine([draft]), /The session is for Tue 15 Dec 17:30, and it isn't written in/)
// Read out once: the card Jess renews after every part of a dictated session is not re-read.
assert.equal(cardsLine([draft], new Set(['Tue 15 Dec 17:30'])), '')
assert.match(cardsLine([draft, ready], new Set(['Tue 15 Dec 17:30'])), /look at on the screen/, 'another card still is')
assert.doesNotMatch(cardsLine([card(3, 'write_session')]), /do it/, 'never invites a voiced yes it would refuse')

assert.equal(spokenText('**Two** things:\n- easy 200\n- [the session](/sessions/4)'), 'Two things: easy 200 the session')

// --- the chat page wires it up ------------------------------------------------
const chat = await readFile(new URL('../src/pages/CoachAI.jsx', import.meta.url), 'utf8')
assert.match(chat, /onFinished\(\(\) => listenRef\.current\(\)\)/, 'the mic opens when the staff finish speaking')
assert.match(chat, /useWakeLock\(talk\)/, 'the screen stays on in Talk mode')
assert.match(chat, /api\.sendAIChatMessageLive\(/, 'Talk mode reads the reply out as it is written')
assert.match(chat, /api\.joinAIChatLive\(/, 'and each ticked colleague the same way')
assert.match(chat, /e\.status !== 404 && e\.status !== 405/, 'a server without the live route is asked the ordinary way')
const api = await readFile(new URL('../src/api.js', import.meta.url), 'utf8')
assert.match(api, /\/ai-chat\/messages-live/)
assert.match(api, /\/ai-chat\/messages\/join-live/)
const speech = await readFile(new URL('../src/staffSpeech.js', import.meta.url), 'utf8')
assert.match(speech, /function finishEarly/, '"finished" comes as the last word ends, not after it')

console.log('Talk mode checks passed')
