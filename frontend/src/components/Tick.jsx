/** A tick box: orange with a tick in it when on. */
export default function Tick({ on, onClick, label, disabled = false }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} aria-label={label} title={label} onClick={onClick} disabled={disabled}
      className={`w-5 h-5 shrink-0 border flex items-center justify-center text-[13px] font-black leading-none ${on ? 'bg-accent-500 border-accent-500 text-on-accent' : 'border-pool-500 text-transparent'} ${disabled ? 'opacity-50' : ''}`}>
      ✓
    </button>
  )
}
