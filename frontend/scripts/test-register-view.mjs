import assert from 'node:assert/strict'

const { splitRegister, visibleEntries, searchOthers, entriesToSave } = await import('../src/registerView.js')

const e = (id, name, o = {}) => ({ swimmer_id: id, swimmer_name: name, expected: false, attended: false, saved: false, ...o })
const entries = [
  e(1, 'Ann Usual', { expected: true, attended: true }),
  e(2, 'Bea Usual', { expected: true }),
  e(3, 'Cal Other'),
  e(4, 'Dee Other', { attended: true }),             // turned up
  e(5, 'Eli Other', { saved: true }),                 // marked absent on an earlier save
  e(6, 'Fay Other'),
]

// Expected first; the ones who turned up next; the rest tucked away.
const view = splitRegister(entries)
assert.equal(view.collapsible, true)
assert.deepEqual(view.expected.map(x => x.swimmer_id), [1, 2])
assert.deepEqual(view.alsoHere.map(x => x.swimmer_id), [4])
assert.deepEqual(view.others.map(x => x.swimmer_id), [3, 5, 6])

// A row tapped this visit stays put even after it is tapped Out again.
assert.deepEqual(splitRegister(entries, new Set([3])).alsoHere.map(x => x.swimmer_id), [3, 4])

// Nobody expected, or everybody expected: nothing to narrow by, so everyone shows.
assert.equal(splitRegister(entries.map(x => ({ ...x, expected: false }))).collapsible, false)
assert.equal(splitRegister(entries.map(x => ({ ...x, expected: true }))).collapsible, false)
assert.equal(visibleEntries(entries.map(x => ({ ...x, expected: false }))).length, 6)
assert.deepEqual(splitRegister(null).expected, [])

// "Mark everyone present" only reaches the swimmers showing.
assert.deepEqual(visibleEntries(entries).map(x => x.swimmer_id), [1, 2, 4])

// Search: by any part of the name, any case, alphabetical; empty lists all.
assert.deepEqual(searchOthers(view.others, 'OTH').map(x => x.swimmer_id), [3, 5, 6])
assert.deepEqual(searchOthers(view.others, 'fa').map(x => x.swimmer_id), [6])
assert.deepEqual(searchOthers(view.others, 'zzz'), [])
assert.deepEqual(searchOthers(view.others, '').map(x => x.swimmer_name), ['Cal Other', 'Eli Other', 'Fay Other'])

// What is saved: expected, turned up, already saved, or tapped. Never a hidden stranger.
assert.deepEqual(entriesToSave(entries).map(x => x.swimmer_id), [1, 2, 4, 5])
assert.deepEqual(entriesToSave(entries, new Set([6])).map(x => x.swimmer_id), [1, 2, 4, 5, 6])
assert.equal(entriesToSave(entries.map(x => ({ ...x, expected: false }))).length, 6, 'With nobody expected, everyone is saved as before.')

console.log('Register view checks passed')
