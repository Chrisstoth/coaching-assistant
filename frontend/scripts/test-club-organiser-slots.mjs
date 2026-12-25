import assert from 'node:assert/strict'

const { defaultSelection, pairsToSave, freePoolFor } = await import('../src/clubOrganiserSlots.js')

const suggestions = [
  { pool_slot_id: 2, co_slot_id: '5801', co_label: 'Mon 05:30 at The Pool' },
  { pool_slot_id: 6, co_slot_id: '5805', co_label: 'Thu 05:30 at The Pool' },
]
assert.deepEqual(defaultSelection(suggestions), { '2:5801': true, '6:5805': true })
assert.deepEqual(defaultSelection(null), {})

const unmatched = [{ co_slot_id: '5806', co_label: 'Thu 18:15 at LT' }, { co_slot_id: '5809', co_label: 'Sun 08:00 at LT' }]
assert.deepEqual(
  pairsToSave(suggestions, { '2:5801': true, '6:5805': false }, { 5806: '4', 5809: '' }, unmatched),
  [
    { pool_slot_id: 2, co_slot_id: '5801', co_label: 'Mon 05:30 at The Pool' },
    { pool_slot_id: 4, co_slot_id: '5806', co_label: 'Thu 18:15 at LT' },
  ],
  'An unticked suggestion and an empty pick are left out.',
)
assert.deepEqual(
  pairsToSave(suggestions, { '2:5801': true, '6:5805': true }, { 5806: '2', 5809: '6' }, unmatched).map(p => p.co_slot_id),
  ['5801', '5805'],
  'A timetable slot already paired is not paired a second time.',
)
assert.deepEqual(pairsToSave([], {}, {}, []), [])

const free = [{ pool_slot_id: 3 }, { pool_slot_id: 4 }]
assert.deepEqual(freePoolFor(free, { 5806: '3' }, '5809').map(p => p.pool_slot_id), [4])
assert.deepEqual(freePoolFor(free, { 5806: '3' }, '5806').map(p => p.pool_slot_id), [3, 4])

console.log('Club Organiser slot checks passed')
