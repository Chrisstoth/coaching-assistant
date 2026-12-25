import assert from 'node:assert/strict'

const { defaultSelection, pairsToSave, freeFor } = await import('../src/clubOrganiserLinks.js')

const suggestions = [
  { swimmer_id: 1, co_user_id: '501', co_name: 'ANNA  BROOKS', confidence: 'same name' },
  { swimmer_id: 2, co_user_id: '502', co_name: 'Mara Ines Voss', confidence: 'close name' },
]
// Only a same-name suggestion starts ticked.
assert.deepEqual(defaultSelection(suggestions), { '1:501': true, '2:502': false })
assert.deepEqual(defaultSelection(null), {})

// Ticked ones plus the coach's own picks, carrying the name Club Organiser used.
const unmatched = [{ co_user_id: '503', co_name: 'Someone New' }, { co_user_id: '504', co_name: 'Another One' }]
assert.deepEqual(
  pairsToSave(suggestions, { '1:501': true, '2:502': false }, { 503: '3', 504: '' }, unmatched),
  [
    { swimmer_id: 1, co_user_id: '501', co_name: 'ANNA  BROOKS' },
    { swimmer_id: 3, co_user_id: '503', co_name: 'Someone New' },
  ],
  'An unticked close name and an empty pick are left out.',
)

// Never two pairs for one swimmer, or one number.
assert.deepEqual(
  pairsToSave(suggestions, { '1:501': true, '2:502': true }, { 503: '1', 504: '2' }, unmatched).map(p => p.co_user_id),
  ['501', '502'],
  'Swimmers 1 and 2 are already paired, so the manual picks for them are dropped.',
)
assert.deepEqual(pairsToSave([], {}, {}, []), [])

// A swimmer picked for one person is not offered for another.
const free = [{ id: 3, name: 'A' }, { id: 4, name: 'B' }]
assert.deepEqual(freeFor(free, { 503: '3' }, '504').map(s => s.id), [4])
assert.deepEqual(freeFor(free, { 503: '3' }, '503').map(s => s.id), [3, 4], 'Their own pick stays available to them.')

console.log('Club Organiser pairing checks passed')
