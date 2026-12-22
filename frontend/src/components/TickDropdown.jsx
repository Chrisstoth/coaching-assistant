import { useEffect, useRef, useState } from 'react'
import Tick from './Tick'

/** A dropdown of tick boxes: pick any number. options: [[key, label, colour?]]. */
export default function TickDropdown({ label, options, value, onChange, empty = 'None picked', disabled = false }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = e => { if (!box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])
  const picked = options.filter(([k]) => value.includes(k))
  const flip = key => onChange(value.includes(key) ? value.filter(x => x !== key) : [...value, key])
  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="listbox" disabled={disabled}
        className="w-full flex items-center gap-2 bg-pool-800 border border-pool-600 rounded-md px-3 py-2 text-sm text-left disabled:opacity-60">
        {label && <span className="text-xs text-pool-400 shrink-0">{label}</span>}
        <span className={`flex-1 min-w-0 truncate ${picked.length ? 'text-pool-100' : 'text-pool-500'}`}>
          {picked.length ? picked.map(([, l]) => l).join(', ') : empty}
        </span>
        <span className="text-pool-400 text-xs" aria-hidden="true">{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div className="absolute z-20 inset-x-0 mt-1 bg-pool-900 border border-pool-600 shadow-xl py-1 max-h-80 overflow-y-auto" role="listbox" aria-multiselectable="true">
          {options.map(([key, text, colour]) => (
            <div key={key} className="flex items-center gap-3 px-3 py-2 border-t border-pool-800 first:border-t-0">
              <Tick on={value.includes(key)} onClick={() => flip(key)} label={text} />
              {colour && <span className="w-2.5 h-2.5 shrink-0" style={{ background: colour }} />}
              <span className="text-sm text-pool-100">{text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
