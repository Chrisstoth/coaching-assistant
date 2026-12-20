// The club's colour, as on the LaneWatch live results site: the coach picks ONE
// colour and every shade the app needs is worked out from it here, so any club
// colour stays readable - text on a club-coloured button turns white or ink,
// club-coloured text darkens on paper and lightens in dark mode, tints stay soft.
//
// The shades fill the app's accent scale (tailwind.config.js), keeping each
// shade's job: 500-700 solid buttons, 200-400 coloured text, 800-950 tints.
// Status colours (red for trouble, amber to chase) and the coach's intensity
// colours keep their meaning and never follow the club colour.
//
// Kept free of React and the DOM (apart from applyClubTheme) so it can be tested.

export const LANEWATCH_BLUE = '#2196f3'

// A few starting points on the settings page; any colour can be picked.
export const CLUB_PRESETS = [
  { name: 'LaneWatch blue', hex: '#2196f3' },
  { name: 'Navy', hex: '#1d3a8a' },
  { name: 'Royal', hex: '#2747c9' },
  { name: 'Sky', hex: '#0ea5e9' },
  { name: 'Teal', hex: '#0f8f86' },
  { name: 'Green', hex: '#15803d' },
  { name: 'Gold', hex: '#e3b021' },
  { name: 'Orange', hex: '#e8641c' },
  { name: 'Red', hex: '#c8102e' },
  { name: 'Maroon', hex: '#7a1f3d' },
  { name: 'Purple', hex: '#6d28d9' },
  { name: 'Black', hex: '#1d1d22' },
]

const WHITE = [255, 255, 255]
const BLACK = [0, 0, 0]
const INK = [16, 16, 20]          // the live site's ink
const CARD_DARK = [30, 30, 38]    // a card in dark mode
const PAGE_DARK = [17, 17, 22]    // the page in dark mode
const STORE_KEY = 'lw:club-theme'

// '#abc', 'abc', '#AABBCC' -> '#aabbcc'; anything else -> null.
export function normaliseHex(value) {
  const raw = String(value || '').trim().replace(/^#/, '').toLowerCase()
  if (/^[0-9a-f]{3}$/.test(raw)) return '#' + raw.split('').map(c => c + c).join('')
  if (/^[0-9a-f]{6}$/.test(raw)) return '#' + raw
  return null
}

export const hexToRgb = hex => {
  const h = normaliseHex(hex) || LANEWATCH_BLUE
  return [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16))
}
export const rgbToHex = rgb => '#' + rgb.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t)

function luminance(rgb) {
  const [r, g, b] = rgb.map(v => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

// Move `rgb` towards `target` only as far as it takes to reach `ratio` against `bg`.
function towards(rgb, target, ratio, bg) {
  for (let t = 0; t <= 1.0001; t += 0.02) {
    const c = mix(rgb, target, t)
    if (contrast(c, bg) >= ratio) return c
  }
  return target
}

// Lighten `rgb` towards white until it is no more than `ratio` from white: a soft
// tint for any colour, however dark.
function soften(rgb, ratio, from = 0.3) {
  for (let t = from; t <= 1.0001; t += 0.02) {
    const c = mix(rgb, WHITE, t)
    if (contrast(c, WHITE) <= ratio) return c
  }
  return WHITE
}

// White text if it reads on the colour (3:1 - buttons carry bold text), else ink.
export function textOn(rgb) {
  return contrast(WHITE, rgb) >= 3 ? WHITE : INK
}

// Every accent shade for both modes, as [r, g, b], plus the text colour on a
// club-coloured button in each mode.
export function clubShades(hex) {
  const c = hexToRgb(hex)

  const light = {
    50: mix(towards(c, INK, 12, WHITE), INK, 0.4),
    100: towards(c, INK, 12, WHITE),
    200: towards(c, INK, 9, WHITE),
    300: towards(c, INK, 6, WHITE),
    400: towards(c, INK, 4.5, WHITE),
    500: c,
    600: mix(c, BLACK, 0.1),
    700: mix(c, BLACK, 0.25),
    800: soften(c, 1.9),
    900: soften(c, 1.9),
    950: soften(c, 1.12, 0.8),
  }

  // A very dark club colour would vanish as a button on the dark page: lift it.
  const solid = contrast(c, CARD_DARK) < 2 ? towards(c, WHITE, 2, CARD_DARK) : c
  const dark = {
    50: mix(c, WHITE, 0.9),
    100: mix(c, WHITE, 0.8),
    200: towards(c, WHITE, 10, CARD_DARK),
    300: towards(c, WHITE, 7, CARD_DARK),
    400: towards(c, WHITE, 4.5, CARD_DARK),
    500: solid,
    600: mix(solid, BLACK, 0.1),
    700: mix(solid, BLACK, 0.25),
    800: mix(c, PAGE_DARK, 0.55),
    900: mix(c, PAGE_DARK, 0.75),
    950: mix(c, PAGE_DARK, 0.87),
  }

  return { light, dark, onLight: textOn(light[600]), onDark: textOn(dark[600]) }
}

const triplet = rgb => rgb.map(v => Math.round(v)).join(' ')

// The CSS that puts the club colour in place of the LaneWatch blue. html:root
// out-ranks the stylesheet's own :root, wherever this lands in the page.
export function clubThemeCss(hex) {
  if (!normaliseHex(hex)) return ''
  const { light, dark, onLight, onDark } = clubShades(hex)
  const vars = (shades, on) => Object.entries(shades).map(([s, rgb]) => `--accent-${s}:${triplet(rgb)}`).join(';') + `;--on-accent:${triplet(on)}`
  return `html:root{${vars(light, onLight)}}html:root[data-mode="dark"]{${vars(dark, onDark)}}`
}

// For printouts and PDFs (always on white paper): the club colour, the text to
// put on it, and a darker shade for coloured text. LaneWatch blue when unset.
export function paperColours(hex) {
  const c = hexToRgb(normaliseHex(hex) || LANEWATCH_BLUE)
  return {
    accent: rgbToHex(c),
    onAccent: rgbToHex(textOn(c)),
    text: rgbToHex(towards(c, INK, 4.5, WHITE)),
    tint: rgbToHex(mix(c, WHITE, 0.88)),
    rgb: c.map(Math.round),
    onRgb: textOn(c).map(Math.round),
  }
}

// Puts the club colour on the page now, and keeps it so the next visit starts
// in the club's colours before the settings have loaded (index.html reads it).
export function applyClubTheme(hex) {
  if (typeof document === 'undefined') return
  const css = clubThemeCss(hex)
  let tag = document.getElementById('club-theme')
  if (!tag && css) {
    tag = document.createElement('style')
    tag.id = 'club-theme'
    document.head.appendChild(tag)
  }
  if (tag) tag.textContent = css
  try {
    if (css) localStorage.setItem(STORE_KEY, css)
    else localStorage.removeItem(STORE_KEY)
  } catch { /* private mode: the colour still applies this visit */ }
}
