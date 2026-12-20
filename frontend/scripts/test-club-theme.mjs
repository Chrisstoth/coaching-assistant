import assert from 'node:assert/strict'

const { normaliseHex, clubShades, clubThemeCss, contrast, paperColours, hexToRgb, CLUB_PRESETS, LANEWATCH_BLUE } =
  await import('../src/clubTheme.js')

const WHITE = [255, 255, 255]
const INK = [16, 16, 20]
const CARD_DARK = [30, 30, 38]

// --- the colour the coach typed -------------------------------------------------
assert.equal(normaliseHex('#C8102E'), '#c8102e')
assert.equal(normaliseHex('c8102e'), '#c8102e')
assert.equal(normaliseHex('#abc'), '#aabbcc')
assert.equal(normaliseHex('red'), null)
assert.equal(normaliseHex(''), null)
assert.equal(clubThemeCss(null), '', 'No club colour: the LaneWatch blue stays.')

// --- any club colour stays readable ---------------------------------------------
// Pale yellow, mid blue, near-black navy, the presets: every one must give
// readable coloured text in both modes and readable text on its buttons.
const colours = ['#ffe600', '#f5f5dc', '#0b1f3a', '#000000', '#ffffff', LANEWATCH_BLUE, ...CLUB_PRESETS.map(p => p.hex)]
for (const hex of colours) {
  const { light, dark, onLight, onDark } = clubShades(hex)
  assert.ok(contrast(light[400], WHITE) >= 4.5, `${hex}: club text on paper is readable`)
  assert.ok(contrast(dark[400], CARD_DARK) >= 4.5, `${hex}: club text in dark mode is readable`)
  assert.ok(contrast(light[300], WHITE) >= contrast(light[400], WHITE), `${hex}: 300 is stronger text than 400 on paper`)
  assert.ok(contrast(onLight, light[600]) >= 3, `${hex}: text on a club button reads (light)`)
  assert.ok(contrast(onDark, dark[600]) >= 3, `${hex}: text on a club button reads (dark)`)
  assert.ok(contrast(dark[500], CARD_DARK) >= 1.99, `${hex}: a club button still shows on a dark card`)
  for (const s of ['800', '900', '950']) assert.ok(contrast(light[s], WHITE) < 2.2, `${hex}: tint ${s} stays soft on paper`)
}

// The club colour itself is the solid colour on paper, untouched.
assert.deepEqual(clubShades('#c8102e').light[500], hexToRgb('#c8102e'))
// Yellow takes ink text, navy takes white - as on the live site.
assert.deepEqual(clubShades('#ffe600').onLight, INK)
assert.deepEqual(clubShades('#1d3a8a').onLight, WHITE)

// --- the CSS ----------------------------------------------------------------------
const css = clubThemeCss('#c8102e')
assert.match(css, /^html:root\{--accent-50:/, 'Out-ranks the stylesheet\'s own :root.')
assert.match(css, /html:root\[data-mode="dark"\]\{/)
assert.match(css, /--accent-500:200 16 46;/)
assert.match(css, /--on-accent:255 255 255/)
for (const s of [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]) assert.match(css, new RegExp(`--accent-${s}:\\d+ \\d+ \\d+`))

// --- printouts -------------------------------------------------------------------
assert.equal(paperColours(null).accent, LANEWATCH_BLUE, 'No club colour: printouts keep the LaneWatch blue.')
const gold = paperColours('#e3b021')
assert.equal(gold.onAccent, '#101014', 'Ink on gold.')
assert.ok(contrast(hexToRgb(gold.text), WHITE) >= 4.5, 'Gold text on paper is darkened until it reads.')

// --- the athlete plan printout carries the club --------------------------------
const { buildPlanHtml } = await import('../src/swimmerPlan.js')
const plan = { title: 'Spring plan', swimmer_name: 'A Swimmer', status: 'draft', period_from: '2027-01-01', period_to: '2027-03-31', sections: [] }
const plain = buildPlanHtml(plan)
assert.doesNotMatch(plain, /class="club"/, 'No club set: no club band.')
assert.match(plain, /border-bottom: 2px solid #111827/, 'No club colour: the plain ink rule.')
const branded = buildPlanHtml(plan, { club: { name: 'Borough <Swim>', logo: 'data:image/png;base64,AAAA', colour: '#c8102e' } })
assert.match(branded, /<div class="club"><img src="data:image\/png;base64,AAAA" alt=""><span>Borough &lt;Swim&gt;<\/span><\/div>/, 'Logo and name head the plan, the name escaped.')
assert.match(branded, /border-bottom: 3px solid #c8102e/, 'The club colour draws the rule.')
assert.match(branded, /Prepared by the coach at Borough &lt;Swim&gt;/)

// --- the session PDF takes the club colour; its own orange until one is set -------
const { readFile } = await import('node:fs/promises')
const pdfSrc = await readFile(new URL('../src/notation/pdf.js', import.meta.url), 'utf8')
assert.match(pdfSrc, /paperColours\(label\.accent \|\| '#e8641c'\)/)
assert.doesNotMatch(pdfSrc, /ORANGE/, 'No orange left hard-coded in the PDF.')
for (const f of ['../src/notation/builderUi.js', '../src/notation/sessionPdf.js']) {
  assert.match(await readFile(new URL(f, import.meta.url), 'utf8'), /accent: /, `${f} passes the club colour to the PDF`)
}

console.log('Club theme checks passed')
