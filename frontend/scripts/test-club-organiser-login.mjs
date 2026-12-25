import assert from 'node:assert/strict'

const { canSignIn, loginBody, sendWords } = await import('../src/clubOrganiserLogin.js')

const typed = { username: ' COACH ', password: 'pw', clubNo: ' 13 ', sectionNo: '07', connected: false }
assert.equal(canSignIn(typed), true)
assert.equal(canSignIn({ ...typed, password: '' }), false)
assert.equal(canSignIn({ ...typed, username: '  ', connected: false }), false)
assert.equal(canSignIn({ username: '', password: '', clubNo: '13', sectionNo: '07', connected: true }), true)

// Typed: the page's own username and password are sent. Stored: neither is.
assert.deepEqual(loginBody(typed), { club_no: '13', section_no: '07', username: 'COACH', password: 'pw' })
assert.deepEqual(loginBody({ ...typed, connected: true }), { club_no: '13', section_no: '07' })
assert.equal('password' in loginBody({ ...typed, connected: true }), false, 'A stored login is never re-sent from the phone.')

// What the coach is told.
assert.equal(sendWords(null).done, true)
assert.deepEqual([sendWords({ status: 'queued' }).done, sendWords({ status: 'sending' }).done], [false, false])
assert.equal(sendWords({ status: 'sent', message: 'Sent.', detail: {} }).needsYou, false)
assert.equal(sendWords({ status: 'sent', message: 'Sent.', unpaired_names: ['A'] }).needsYou, true, 'Unpaired swimmers are worth a look.')
for (const status of ['partial', 'failed', 'needs_login']) assert.equal(sendWords({ status }).needsYou, true, status)
assert.equal(sendWords({ status: 'skipped', message: 'Not yet.' }).needsYou, false)

console.log('Club Organiser login checks passed')
