/** @type {import('tailwindcss').Config} */
import plugin from 'tailwindcss/plugin'
import twColors from 'tailwindcss/colors'

// The LaneWatch look, as on the live results site: warm paper, ink and the family
// blue in light mode; near-black with the same blue in dark mode. <html data-mode>
// says which (index.html sets it before anything is drawn - the coach's own pick
// from the sun/moon button, else the phone's setting).
//
// Every colour the pages use is a variable, so one class works in both modes. Each
// shade keeps its JOB rather than its brightness: pool-900 is the page, 800 a card,
// 700 an input or chip, 600 a line, 500-100 text from quiet to strongest.

const hex = h => h.replace('#', '').match(/../g).map(x => parseInt(x, 16)).join(' ')

const POOL = {
  //        light (paper)  dark
  950: ['#101014', '#07070a'],   // veils behind dialogs
  900: ['#faf9f6', '#111116'],   // page
  800: ['#ffffff', '#1e1e26'],   // cards, bars
  750: ['#f7f6f2', '#24242d'],
  700: ['#f3f1ec', '#2a2a33'],   // inputs, chips, raised surfaces
  600: ['#dcd8cf', '#3a3a44'],   // lines and borders
  500: ['#6c6c73', '#8a8990'],   // quiet text
  400: ['#55555c', '#a5a3a0'],   // secondary text
  300: ['#3c3c42', '#c9c7c2'],   // body text
  200: ['#1d1d22', '#e3e1dc'],   // main text
  100: ['#101014', '#f6f5f1'],   // headings, strongest text
}

// The family blue. 500-700 are solid buttons in both modes; 200-400 are blue text
// (darker on paper so it stays readable); 800-950 are tints behind things.
const ACCENT = {
  50: ['#051a2d', '#e3f2fd'],
  100: ['#082844', '#cfe6fb'],
  200: ['#0d4778', '#bbdefb'],
  300: ['#1565c0', '#90caf9'],
  400: ['#1972b9', '#64b5f6'],
  500: ['#2196f3', '#2196f3'],
  600: ['#1e88e5', '#1e88e5'],
  700: ['#1565c0', '#1565c0'],
  800: ['#9bd0fa', '#0d4778'],
  900: ['#9bd0fa', '#082844'],
  950: ['#e2f1fd', '#051a2d'],
}

// Status colours (red for trouble, amber to chase, teal ready...) were picked for a
// dark page. On paper the same jobs need the other end of each scale: light text
// shades become dark ones, dark tints become light ones, solid buttons stay put.
const STATUS = ['red', 'amber', 'teal', 'green', 'blue', 'emerald', 'yellow', 'indigo',
  'orange', 'purple', 'gray', 'sky', 'pink']
const SHADES = ['50', '100', '200', '300', '400', '500', '600', '700', '800', '900', '950']
const ON_PAPER = { 50: 950, 100: 900, 200: 800, 300: 800, 400: 700, 500: 500, 600: 600,
  700: 700, 800: 300, 900: 300, 950: 100 }

const v = name => `rgb(var(--${name}) / <alpha-value>)`
const scale = (prefix, shades) => Object.fromEntries(shades.map(s => [s, v(`${prefix}-${s}`)]))

const light = { '--on-accent': '255 255 255' }   // text on a club-coloured button
const dark = { '--on-accent': '255 255 255' }
// Printed sheets are real paper whatever the mode: inside .lw-paper the status
// colours are Tailwind's own again (gray-900 is dark text on white).
const paper = {}
for (const [s, [l, d]] of Object.entries(POOL)) { light[`--pool-${s}`] = hex(l); dark[`--pool-${s}`] = hex(d) }
for (const [s, [l, d]] of Object.entries(ACCENT)) { light[`--accent-${s}`] = hex(l); dark[`--accent-${s}`] = hex(d) }
for (const name of STATUS) {
  for (const s of SHADES) {
    light[`--${name}-${s}`] = hex(twColors[name][ON_PAPER[s]])
    dark[`--${name}-${s}`] = hex(twColors[name][s])
    paper[`--${name}-${s}`] = hex(twColors[name][s])
  }
}

export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        pool: scale('pool', Object.keys(POOL)),
        // The club's colour (clubTheme.js replaces these shades at run time).
        accent: scale('accent', Object.keys(ACCENT)),
        'on-accent': 'rgb(var(--on-accent) / <alpha-value>)',
        ...Object.fromEntries(STATUS.map(name => [name, scale(name, SHADES)])),
      },
      // Squared off, like Home's Session Desk: every rounded-* corner is small and
      // tight. rounded-full stays a circle, for dots, avatars and round buttons.
      borderRadius: {
        sm: '2px',
        DEFAULT: '4px',
        md: '5px',
        lg: '5px',
        xl: '6px',
        '2xl': '6px',
        '3xl': '6px',
      },
      fontFamily: {
        sans: ['Montserrat', 'system-ui', 'sans-serif'],
        brand: ['Orbitron', 'Oxanium', 'sans-serif'],
        display: ['Oxanium', 'Montserrat', 'sans-serif'],
      },
    },
  },
  plugins: [
    plugin(({ addBase }) => addBase({
      ':root': { ...light, colorScheme: 'light' },
      ':root[data-mode="dark"]': { ...dark, colorScheme: 'dark' },
      '.lw-paper': { ...paper, colorScheme: 'light' },
    })),
  ],
}
