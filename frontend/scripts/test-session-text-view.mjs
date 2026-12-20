// The Session Builder's text view: the whole session written as one piece of
// text, headings for blocks, read into the session as the coach types.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { JSDOM } from 'jsdom'

const here = dirname(fileURLToPath(import.meta.url))
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url: 'http://localhost/', pretendToBeVisual: true })
const { window } = dom
for (const k of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'KeyboardEvent', 'MouseEvent', 'Event', 'getComputedStyle', 'localStorage']) {
  Object.defineProperty(globalThis, k, { value: k === 'window' ? window : window[k], configurable: true, writable: true })
}
window.scrollTo = () => {}
globalThis.requestAnimationFrame = fn => setTimeout(fn, 0)

const { mountBuilder } = await import('../src/notation/builderUi.js')
const N = await import('../src/notation/core.js')

const root = window.document.getElementById('root')
const $ = s => root.querySelector(s)
const click = el => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
const typeAll = text => { const ta = $('#writeText'); ta.value = text; ta.dispatchEvent(new window.Event('input', { bubbles: true })) }
const wait = ms => new Promise(r => setTimeout(r, ms))

const sheet = `Warmup
300 Easy
10 x 75 kick (1:35/1:45) as Alt Fast / Kinda Fast
200 Easy Dr/Sw
8 x 25 as Fly Kick 1 Easy 1 Fast (45)
100 Easy Dr/Sw

Prep
10 x 50 Technical / Swim at elevated level of choice (+15)

Main
1 x 400 Pull Paddle
4x
\t1 x 125 as 25 Faster 50 Steady 50 Stronger (2:00)
\t1 x 100 as PB + 15 (1:30)

1 x 400 Pull Paddle
4x
\t1 x 75 as 25 Faster 50 Steady (1:15/20)
\t1 x 50 as Steady (50/55)
`

// a new session opens in the text view, its starter blocks as headings
{
  const blank = { title: '', date: '2026-12-20', slot: 'AM', groups: [], blocks: [N.newBlock('Warm up'), N.newBlock('Main set'), N.newBlock('Swim down')] }
  const saves = []
  const b = mountBuilder(root, { id: 1, session: blank, effSys: 'effort20', view: 'text', save: async s => { saves.push(s); return {} } })
  assert.equal(b.view(), 'text')
  assert.ok(root.classList.contains('sb-text'))
  assert.equal($('#vText').getAttribute('aria-pressed'), 'true')
  assert.equal($('#writeText').value, 'Warm up\n\nMain set\n\nSwim down')

  // a coach's session sheet, pasted in: three blocks, rounds from the tabs, totals as it's read
  typeAll(sheet)
  await wait(400)
  let s = b.getSession()
  assert.deepEqual(s.blocks.map(x => x.name), ['Warmup', 'Prep', 'Main'])
  assert.deepEqual(s.blocks.map(x => N.statsOf(x.items).dist), [1550, 500, 2200])
  const main = s.blocks[2].items
  assert.deepEqual(main.map(n => n.t), ['line', 'round', 'line', 'round'])
  assert.deepEqual([main[3].items[0].int, main[3].items[0].int2], [75, 80], '(1:15/20) is 1:15 and 1:20')
  assert.equal(s.blocks[1].items[0].rest, 15, '(+15) is 15s rest')
  assert.match($('#summary').textContent, /4,250/)
  assert.match($('#writeBlocks').textContent, /Prep.*500 m/)
  assert.match($('#writeBlocks').textContent, /no send-off or swim time/, 'the rest set with no swim time is pointed out')
  assert.equal($('#writeText').value, sheet, 'the text stays as the coach wrote it')
  await b.flush()
  assert.equal(saves.at(-1).blocks.length, 3, 'saved through the app')

  // Plan shows the same session as rows; back to text writes it out again
  click($('#vEdit'))
  assert.equal(b.view(), 'edit')
  assert.ok(!root.classList.contains('sb-text'))
  assert.equal(root.querySelectorAll('#blocks .block').length, 3)
  click($('#vText'))
  assert.equal($('#writeText').value, N.sessionEditText(b.getSession()))

  // Ctrl+Z (outside the text) undoes the whole text edit
  typeAll($('#writeText').value + '\n\nSwim down\n200 easy')
  await wait(400)
  assert.equal(b.getSession().blocks.length, 4)
  window.document.body.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true }))
  assert.equal(b.getSession().blocks.length, 3)
  assert.ok(!/Swim down/.test($('#writeText').value), 'the text follows the undo')

  // leaving straight after typing still keeps what was typed
  typeAll($('#writeText').value + '\n\nKick\n4x50 kick @1:10')
  click($('#vEdit'))
  assert.equal(b.getSession().blocks.at(-1).name, 'Kick')
  b.destroy()
}

// a written session with groups: editing one block leaves the others exactly as they were
{
  const sample = JSON.parse(readFileSync(join(here, '..', '..', 'shared', 'notation', 'sessions', 's-261005-am.json'), 'utf8')).session
  const b = mountBuilder(root, { id: 2, session: sample, effSys: 'effort20', save: async () => ({}) })
  assert.equal(b.view(), 'edit')
  const before = b.getSession()
  b.setView('text')
  const text = $('#writeText').value
  assert.equal(text, N.sessionEditText(before))
  for (const g of before.groups) if (before.blocks.some(x => (x.groups || []).includes(g.id))) assert.ok(text.includes(g.name), `${g.name} named in a heading`)

  // switching views without touching the text changes nothing
  b.setView('edit')
  assert.deepEqual(b.getSession().blocks, before.blocks)

  b.setView('text')
  const lines = $('#writeText').value.split('\n')
  const last = before.blocks.length - 1
  lines.push('4x25 fast @0:45')
  typeAll(lines.join('\n'))
  await wait(400)
  const after = b.getSession()
  before.blocks.slice(0, last).forEach((x, i) => assert.deepEqual(after.blocks[i], x, `block ${x.name} untouched`))
  assert.equal(after.blocks[last].id, before.blocks[last].id)
  assert.deepEqual(after.blocks[last].items.slice(0, -1), before.blocks[last].items, 'the sets already there keep their ids')
  b.destroy()
}

console.log('Session builder text view checks passed')
process.exit(0)
