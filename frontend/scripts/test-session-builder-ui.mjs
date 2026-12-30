// The Session Builder screen works inside the app: it opens a saved session,
// takes typed sets, undoes, wraps rounds, switches groups and views, saves
// through the app, ignores the rest of the page and cleans up after itself.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { JSDOM } from 'jsdom'

const here = dirname(fileURLToPath(import.meta.url))
const dom = new JSDOM('<!doctype html><html><body><div id="outside"><button data-act="add-block" id="stray">x</button></div><div id="root"></div></body></html>', { url: 'http://localhost/', pretendToBeVisual: true })
const { window } = dom
for (const k of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'KeyboardEvent', 'MouseEvent', 'Event', 'getComputedStyle', 'localStorage']) {
  Object.defineProperty(globalThis, k, { value: k === 'window' ? window : window[k], configurable: true, writable: true })
}
window.scrollTo = () => {}
globalThis.requestAnimationFrame = fn => setTimeout(fn, 0)

const { mountBuilder } = await import('../src/notation/builderUi.js')
const { totalsFor, normalizeSession } = await import('../src/notation/core.js')

const sample = JSON.parse(readFileSync(join(here, '..', '..', 'shared', 'notation', 'sessions', 's-261005-am.json'), 'utf8')).session
const saves = []
const root = window.document.getElementById('root')
const decided = []
const api = mountBuilder(root, { id: 42, session: sample, effSys: 'effort20', brand: 'BPSC', save: async s => { saves.push(s); return { ok: true } },
  onComment: (c, action) => decided.push([c.id, action]) })
const $ = s => root.querySelector(s)
const $$ = s => [...root.querySelectorAll(s)]
const key = (el, k, extra = {}) => el.dispatchEvent(new window.KeyboardEvent('keydown', { key: k, bubbles: true, ...extra }))
const click = el => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))

// opens the saved session with its blocks, groups and totals
assert.ok(root.classList.contains('sb'))
assert.equal($$('#blocks .block').length, sample.blocks.length)
assert.equal($('#brandName').textContent, 'BPSC')
assert.match($('#summary').textContent, /3,400/)
assert.equal($$('#gtabs button').length, 3, 'All groups + two group tabs')

// typing a set into a block's add box adds it and saves through the app
const firstBlock = api.getSession().blocks[0]
const q = () => $(`#q-${firstBlock.id}`)   // the add box is redrawn after every change
const typeIn = text => { const el = q(); el.value = text; el.dispatchEvent(new window.Event('input', { bubbles: true })); return el }
const type = text => { const el = typeIn(text); key(el, 'Enter'); key(el, 'Enter') }   // Enter shows the preview, Enter again adds
type('4x50 @1:00 [16]')
let s = api.getSession()
assert.equal(s.blocks[0].items.length, firstBlock.items.length + 1)
const added = s.blocks[0].items.at(-1)
assert.deepEqual([added.reps, added.dist, added.int, added.eff], [4, 50, 60, '16'])

// the add box previews first: one Enter shows it, a change starts over, the second Enter adds
{
  const n0 = api.getSession().blocks[0].items.length
  let el = typeIn('2x100 @1:30')
  assert.match($(`#qp-${firstBlock.id}`).textContent, /200 m/, 'the preview shows as you type')
  key(el, 'Enter')
  assert.equal(api.getSession().blocks[0].items.length, n0, 'one Enter only previews')
  assert.match($(`#qp-${firstBlock.id}`).textContent, /Enter again to add/)
  el = typeIn('2x100 @1:35')
  key(el, 'Enter')
  assert.equal(api.getSession().blocks[0].items.length, n0, 'a change since the preview means Enter only refreshes it')
  key(el, 'Enter', { shiftKey: true })
  assert.equal(api.getSession().blocks[0].items.length, n0, 'Shift+Enter only makes a new line')
  assert.ok(q().value.includes('\n'))
  q().value = '2x100 @1:35\n  1) Kick\n  2) Drill'; q().dispatchEvent(new window.Event('input', { bubbles: true }))
  key(q(), 'Enter'); key(q(), 'Enter')
  const it = api.getSession().blocks[0].items
  assert.equal(it.length, n0 + 1, 'several lines add as one set with numbered lines')
  assert.match(it.at(-1).desc, /1\) Kick 2\) Drill/)
  assert.equal(q().value, '', 'the box is empty after adding')
  const el2 = typeIn('3x50 @50'); el2.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true }))
  assert.equal(api.getSession().blocks[0].items.length, n0 + 2, 'Ctrl+Enter adds at once')
  window.document.activeElement.blur()
  key(window.document.body, 'z', { ctrlKey: true }); key(window.document.body, 'z', { ctrlKey: true })   // back to the one set added above
  assert.equal(api.getSession().blocks[0].items.length, n0, 'undo takes the two added sets off')
}
await api.flush()
assert.equal(saves.length, 1)
assert.equal(totalsFor(normalizeSession(saves[0]))[0].dist, 3600)

// Ctrl+Z (with nothing being typed in) undoes it
key(window.document.body, 'z', { ctrlKey: true })
assert.equal(api.getSession().blocks[0].items.length, firstBlock.items.length)

// select two sets with their dots and press 2: they become a 2x round
type('100 easy')
type('50 fast')
s = api.getSession()
const [a, b] = s.blocks[0].items.slice(-2)
click(root.querySelector(`.node[data-id="${a.id}"] .grip`))
click(root.querySelector(`.node[data-id="${b.id}"] .grip`))
key(window.document.body, '2')
const last = api.getSession().blocks[0].items.at(-1)
assert.equal(last.t, 'round')
assert.equal(last.times, 2)
assert.deepEqual(last.items.map(n => n.dist), [100, 50])

// a talk before a set: typed in the add box, it adds time but no metres, and shows as a talk row
const timeOf = () => totalsFor(normalizeSession(JSON.parse(JSON.stringify(api.getSession()))))[0]
const t0 = timeOf()
type('Talk 3 min purpose of the set')
let talk = api.getSession().blocks[0].items.at(-1)
assert.deepEqual([talk.talk, talk.desc, talk.dist], [180, 'purpose of the set', null])
assert.equal(timeOf().time, t0.time + 180, 'the talk counts toward the session time')
assert.equal(timeOf().dist, t0.dist, 'a talk has no metres')
assert.ok(root.querySelector(`.node.talk[data-id="${talk.id}"] .tlab`), 'drawn as a talk row')
// its time can be changed in the row, and reads back as m:ss
const cell = root.querySelector(`#f-${talk.id}-talk`)
cell.value = '90s'; cell.dispatchEvent(new window.Event('input', { bubbles: true }))
assert.equal(api.getSession().blocks[0].items.at(-1).talk, 90)
cell.value = 'soon'; cell.dispatchEvent(new window.Event('input', { bubbles: true }))
assert.ok(cell.classList.contains('bad'))
assert.equal(api.getSession().blocks[0].items.at(-1).talk, 90, 'an unreadable time keeps the last good one')
cell.dispatchEvent(new window.FocusEvent('focusout', { bubbles: true }))
assert.equal(cell.value, '1:30')
// the × on a talk row turns it off again, and that can be undone
click(root.querySelector(`.node.talk[data-id="${talk.id}"] [data-act="del-talk"]`))
assert.ok(!api.getSession().blocks[0].items.some(n => n.talk != null))
key(window.document.body, 'z', { ctrlKey: true })
assert.equal(api.getSession().blocks[0].items.at(-1).id, talk.id)
key(window.document.body, 'z', { ctrlKey: true })   // the cell edits aren't undo steps: this takes the typed talk back out
assert.ok(!api.getSession().blocks[0].items.some(n => n.talk != null))
// every gap before a set has a "+ Talk" slot; one click puts a 2:00 talk there with its time ready to type over
const setBefore = api.getSession().blocks[0].items[0]
assert.equal($$(`.block[data-id="${firstBlock.id}"] .items[data-parent="${firstBlock.id}"] > .tadd`).length, api.getSession().blocks[0].items.length)
click(root.querySelector(`[data-act="add-talk"][data-before="${setBefore.id}"]`))
talk = api.getSession().blocks[0].items[0]
assert.equal(talk.talk, 120)
assert.equal(api.getSession().blocks[0].items[1].id, setBefore.id)
assert.equal(window.document.activeElement.id, `f-${talk.id}-talk`, 'the cursor goes to the talk’s time')
assert.ok(!root.querySelector(`[data-act="add-talk"][data-before="${setBefore.id}"]`), 'no second slot once a talk is there')
// the slot before a block's first set is the talk between blocks
const blk = api.getSession().blocks[1]
click(root.querySelector(`[data-act="add-talk"][data-before="${blk.items[0].id}"]`))
assert.equal(api.getSession().blocks[1].items[0].talk, 120)
// poolside shows it, with its time
click($('#vPool'))
assert.ok($('#pool .pl.talk'))
assert.match($('#pool .pl.talk').textContent, /Talk.*2:00/)
click($('#vEdit'))
key(window.document.body, 'z', { ctrlKey: true }); key(window.document.body, 'z', { ctrlKey: true })
assert.ok(!api.getSession().blocks.some(bk => (bk.items || []).some(n => n.talk != null)))

// a group's tab shows only the blocks it swims
const tabs = $$('#gtabs button')
click(tabs[1])
assert.ok($$('#blocks .block').length < sample.blocks.length)
click(tabs[0])

// poolside view
click($('#vPool'))
assert.equal($('#pool').hidden, false)
assert.match($('#pool').textContent, /Warm Up/i)
click($('#vEdit'))

// the rest of the page can't trigger builder actions
const before = api.getSession().blocks.length
click(window.document.getElementById('stray'))
assert.equal(api.getSession().blocks.length, before)

// the staff's comments sit under the set they're about, and the buttons answer them
const target = api.getSession().blocks[1].items[0]
api.setComments([{ id: 7, name: 'Fiona', flag: 'safety', message: 'Third race-pace day in a row', line_id: target.id, status: 'open' },
                 { id: 8, name: 'Erin', flag: 'preference', message: 'Answered already', line_id: target.id, status: 'dismissed' }])
const pins = [...root.querySelectorAll('.sc-pin')]
assert.equal(pins.length, 1, 'only open comments show')
assert.ok(root.querySelector(`.node[data-id="${target.id}"] .sc-pin.safety`))
click(pins[0].querySelector('[data-cmt="dismiss"]'))
assert.deepEqual(decided, [[7, 'dismiss']])
assert.match(pins[0].textContent, /Acknowledge/, 'a safety flag is acknowledged, not dismissed')
q().focus(); type('100 easy')
assert.equal(root.querySelectorAll('.sc-pin').length, 1, 'comments stay pinned when the session redraws')

// Jess's draft goes in as new blocks, and Undo takes it out
const before2 = api.getSession().blocks.length
api.addBlocks([{ id: 'jb1', name: 'Kick', groups: [], items: [{ id: 'jl1', t: 'line', reps: 8, dist: 50, desc: 'Kick', int: 60, int2: null, rest: null, est: null, eff: '15' }] }], { title: 'Kick day' })
assert.equal(api.getSession().blocks.at(-1).name, 'Kick')
assert.equal(api.getSession().blocks.length, before2 + 1)
key(window.document.body, 'z', { ctrlKey: true })
assert.equal(api.getSession().blocks.length, before2)

// closing saves what's pending, then removes the builder and its listeners
type('200 swim down')
api.destroy()
await new Promise(r => setTimeout(r, 0))
assert.equal(root.innerHTML, '')
assert.ok(saves.length >= 2, 'pending changes were saved on close')
key(window.document.body, 'z', { ctrlKey: true })   // no builder listeners left to throw

// the poolside PDF builds, with the squad header and footer from the club's settings
const { jsPDF } = await import('jspdf')
const { buildSessionPdf } = await import('../src/notation/pdf.js')
const pdfText = buildSessionPdf(jsPDF, normalizeSession(JSON.parse(JSON.stringify(sample))), null, null, '5 Nov 2026',
  { header: 'Silver 1 · Session plan', footer: 'BPSC Session Builder' }).output()
assert.match(pdfText, /SILVER 1 · SESSION PLAN|SILVER 1 \267 SESSION PLAN|SILVER 1/)
assert.match(pdfText, /BPSC Session Builder/)
assert.match(pdfText, /WARM UP/)
// talks print, with their time
const talkSession = JSON.parse(readFileSync(join(here, '..', '..', 'shared', 'notation', 'sessions', 'talk-between-sets.json'), 'utf8')).session
const talkPdf = buildSessionPdf(jsPDF, normalizeSession(talkSession), null, null, '13 Nov 2026').output()
assert.match(talkPdf, /TALK/)
assert.match(talkPdf, /3:00/)

// a club's own scale: listed in the picker beside the standard ones it hasn't hidden, and shown in its own words
const { EFF_SYSTEMS, effFromCanon, useScales } = await import('../src/notation/core.js')
const mine = { key: 'c-test', name: 'Silver 1 colours', short: 'Colour', colored: true,
  zones: EFF_SYSTEMS.bpsc.zones.map((z, i) => i === 3 ? { ...z, label: 'Crimson' } : z) }
const root2 = window.document.createElement('div'); window.document.body.appendChild(root2)
const b2 = mountBuilder(root2, { id: 43, session: { ...sample, effSys: 'c-test' }, effSys: 'effort20', save: async () => ({ ok: true }),
  scales: [{ key: 'effort20', name: 'Effort /20' }, { key: 'sweetenham', name: 'Sweetenham' }, { key: 'c-test', name: 'Silver 1 colours' }],
  customScales: [mine] })
assert.deepEqual([...root2.querySelectorAll('#m-effsys option')].map(o => o.value), ['effort20', 'sweetenham', 'c-test'])
assert.equal(effFromCanon('17', 'c-test'), 'Crimson')
assert.equal(EFF_SYSTEMS.bpsc.zones[3].label, 'Red', 'the standard scale is untouched')
assert.ok(root2.querySelector('#scaleChart').textContent.includes('Silver 1 colours'))
b2.destroy(); useScales([])

// who swims each group: a count on each group chip opens the app's chooser; saving it updates the count
const asked = []
const root3 = window.document.createElement('div'); window.document.body.appendChild(root3)
const b3 = mountBuilder(root3, { id: 44, session: sample, effSys: 'effort20', save: async () => ({ ok: true }), onWho: gid => asked.push(gid) })
const chips = () => [...root3.querySelectorAll('#groupsEdit .gwho')]
assert.ok(b3.groups().length >= 2)
assert.equal(chips().length, b3.groups().length, 'one "who" button per group')
const g0 = b3.groups()[0]
assert.match(g0.color, /^#/)
chips()[0].dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
assert.deepEqual(asked, [g0.id])
b3.setGroupSwimmers([{ id: g0.id, swimmer_ids: [1, 2, 3] }])
assert.equal(chips()[0].textContent, '3')
assert.deepEqual(b3.getSession().groups[0].swimmer_ids, [1, 2, 3])
b3.destroy()
const root4 = window.document.createElement('div'); window.document.body.appendChild(root4)
const b4 = mountBuilder(root4, { id: 45, session: sample, effSys: 'effort20', save: async () => ({ ok: true }) })
assert.equal(root4.querySelectorAll('#groupsEdit .gwho').length, 0, 'no "who" button when the app does not offer it')
b4.destroy()

// adding a group: the squad's groups to pick from (the app leaves out ones nobody is in), or type your own
const plan = [{ training_group_id: 7, name: 'Performance', swimmer_ids: [1, 2] }, { training_group_id: 8, name: 'Development', swimmer_ids: [3] }]
const root6 = window.document.createElement('div'); window.document.body.appendChild(root6)
const b6 = mountBuilder(root6, { id: 47, session: { ...sample, groups: [] }, effSys: 'effort20', save: async () => ({ ok: true }), planGroups: async () => plan })
assert.equal(b6.groups().length, 0, 'nothing is added for the coach')
click(root6.querySelector('[data-act="add-group"]')); await new Promise(r => setTimeout(r, 0))
const offered = [...root6.querySelectorAll('#pop [data-addg]')]
assert.deepEqual(offered.map(o => o.dataset.addg), ['0', '1', 'own'])
click(offered[0])
assert.deepEqual(b6.getSession().groups.map(g => [g.name, g.training_group_id, g.swimmer_ids]), [['Performance', 7, [1, 2]]])
click(root6.querySelector('[data-act="add-group"]')); await new Promise(r => setTimeout(r, 0))
assert.deepEqual([...root6.querySelectorAll('#pop [data-addg]')].map(o => o.dataset.addg), ['0', 'own'], 'a group already added is not offered again')
click(root6.querySelector('#pop [data-addg="own"]'))
assert.equal(b6.getSession().groups.length, 2)
assert.equal(b6.getSession().groups[1].swimmer_ids, undefined, 'a typed group starts with nobody in it')
b6.destroy()
const root7 = window.document.createElement('div'); window.document.body.appendChild(root7)
const b7 = mountBuilder(root7, { id: 48, session: { ...sample, groups: [] }, effSys: 'effort20', save: async () => ({ ok: true }), planGroups: async () => [] })
click(root7.querySelector('[data-act="add-group"]')); await new Promise(r => setTimeout(r, 0))
assert.equal(b7.getSession().groups.length, 1, 'with no groups to offer, a blank one is added to type into')
b7.destroy()

// poolside notes: the app hears which view is showing, a tapped set says which set it
// was, sets already noted carry a marker, and nothing happens on a tap while editing
const views = [], tapped = []
const root5 = window.document.createElement('div'); window.document.body.appendChild(root5)
const b5 = mountBuilder(root5, { id: 46, session: sample, effSys: 'effort20', save: async () => ({ ok: true }),
  onView: v => views.push(v), onPoolNote: ref => tapped.push(ref) })
const firstSet = b5.getSession().blocks[0].items.find(n => n.t === 'line')
root5.querySelector(`#blocks .node[data-id="${firstSet.id}"]`)?.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
assert.deepEqual(tapped, [], 'tapping a set while editing does not open a note')
b5.setView('pool')
assert.deepEqual(views, ['pool'])
assert.equal(b5.view(), 'pool')
const poolLine = root5.querySelector(`#pool [data-nid="${firstSet.id}"]`)
assert.ok(poolLine, 'each poolside set says which set it is')
poolLine.querySelector('.pd').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
assert.deepEqual(tapped, [{ block_id: b5.getSession().blocks[0].id, line_id: firstSet.id }])
b5.setNoted([firstSet.id])
assert.ok(root5.querySelector(`#pool [data-nid="${firstSet.id}"]`).classList.contains('noted'))
assert.equal(root5.querySelectorAll('#pool .noted').length, 1)
b5.destroy()
poolLine.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
assert.equal(tapped.length, 1, 'the tap listener goes with the builder')

// poolside ticks: a set, a block and each time through a round can be ticked off,
// without opening a note; they stay on this phone and each group has its own
{
  window.localStorage.clear()
  globalThis.confirm = () => true
  const seen = []
  const root6 = window.document.createElement('div'); window.document.body.appendChild(root6)
  const open = () => mountBuilder(root6, { id: 47, session: sample, effSys: 'effort20', save: async () => ({ ok: true }), onPoolNote: ref => seen.push(ref) })
  let b6 = open(); b6.setView('pool')
  const $6 = s => root6.querySelector(s)
  const s6 = b6.getSession(), block = s6.blocks[0], line = block.items.find(n => n.t === 'line')
  click($6(`#pool [data-done="${line.id}"]`))
  assert.deepEqual(seen, [], 'a tick is not a note')
  assert.ok($6(`#pool .pl[data-nid="${line.id}"]`).classList.contains('done'))
  assert.equal($6(`#pool [data-done="${line.id}"]`).getAttribute('aria-pressed'), 'true')
  click($6(`#pool [data-done="${block.id}"]`))
  assert.ok($6('#pool .pblock').classList.contains('done'), 'a whole block (warm up done)')

  let round = null
  for (const b of s6.blocks) for (const n of b.items) if (!round && n.t === 'round') round = n
  if (round) {
    round.times = round.times || 1
    if (round.times > 1) {
      const pip = r => $6(`#pool [data-done="${round.id}"][data-r="${r}"]`)
      click(pip(1))
      assert.equal(pip(1).getAttribute('aria-pressed'), 'true', 'once through')
      assert.equal(pip(2).getAttribute('aria-pressed'), 'false')
      click(pip(round.times))
      assert.ok(pip(round.times).closest('.pr').classList.contains('done'), 'all the way through: the round is done')
      click(pip(round.times))
      assert.equal(pip(round.times).getAttribute('aria-pressed'), 'false', 'tapping the last one takes it back')
      assert.equal(pip(round.times - 1).getAttribute('aria-pressed'), 'true')
    }
  }

  // back on the phone later: still ticked
  b6.destroy(); b6 = open(); b6.setView('pool')
  assert.ok($6(`#pool .pl[data-nid="${line.id}"]`).classList.contains('done'), 'ticks survive leaving the page')

  // another group has its own ticks
  const g = (b6.getSession().groups || [])[0]
  if (g) {
    click($6(`#pool [data-act="tab"][data-gid="${g.id}"]`))
    assert.equal(root6.querySelectorAll('#pool .done').length, 0, `${g.name} starts with nothing ticked`)
    click($6('#pool [data-act="tab"][data-gid=""]'))
  }
  click($6('#pool [data-done-clear]'))
  assert.equal(root6.querySelectorAll('#pool .done, #pool [aria-pressed="true"].ptick').length, 0, 'cleared')
  b6.destroy()
}

// poolside split screen: two groups at once, top and bottom, each ticked and scrolled on its own
{
  window.localStorage.clear()
  const root7 = window.document.createElement('div'); window.document.body.appendChild(root7)
  const b7 = mountBuilder(root7, { id: 48, session: sample, effSys: 'effort20', save: async () => ({ ok: true }) })
  const $7 = s => root7.querySelector(s), $$7 = s => [...root7.querySelectorAll(s)]
  b7.setView('pool')
  const groups = b7.getSession().groups
  assert.ok(groups.length >= 2, 'the sample has groups to split')
  assert.ok($7('#pool [data-act="split-on"]'), 'poolside offers the split screen')
  click($7('#pool [data-act="split-on"]'))
  assert.ok($7('#pool').classList.contains('split'))
  const panes = $$7('#pool .ppane')
  assert.equal(panes.length, 2)
  assert.deepEqual(panes.map(p => p.dataset.gid), [groups[0].id, groups[1].id], 'the first two groups to start')
  assert.equal($$7('#pool [data-pscroll]').length, 2, 'each half scrolls on its own')

  // a tick in one half is that group's alone
  const tickIn = i => $$7('#pool .ppane')[i].querySelector('.pl .ptick')
  click(tickIn(0))
  assert.ok($$7('#pool .ppane')[0].querySelector('.pl.done'), 'ticked in the top half')
  assert.equal($$7('#pool .ppane')[1].querySelectorAll('.pl.done').length, 0, 'the bottom half is untouched')

  // the scroll of a half survives a tick
  $$7('#pool [data-pscroll]')[1].scrollTop = 120
  click(tickIn(0))
  assert.equal($$7('#pool [data-pscroll]')[1].scrollTop, 120)

  // change the bottom half's group (the third, or the first if there are only two)
  const other = groups[2] || groups[0]
  click($7(`#pool [data-act="pane-group"][data-pane="1"][data-gid="${other.id}"]`))
  assert.equal($$7('#pool .ppane')[1].dataset.gid, other.id)
  assert.equal($$7('#pool .ppane').length, 2)

  // the choice is kept for next time, and Exit goes back to the one-group view
  assert.equal(window.localStorage.getItem('sb.poolSplit'), '1')
  click($7('#pool [data-act="split-off"]'))
  assert.ok(!$7('#pool').classList.contains('split'))
  assert.ok($7('#pool .ptabs'), 'the group buttons are back')
  assert.equal(window.localStorage.getItem('sb.poolSplit'), '0')
  b7.destroy()
}

console.log('Session builder screen checks passed')
process.exit(0)
