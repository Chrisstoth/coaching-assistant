import { STAFF_COVERS, STAFF_ORDER, staffLabel, staffStyle, toggleStaff } from '../staffRoom'
import StaffAvatar from './StaffAvatar'

// Choosing who is in the conversation: the button and name chips above the
// message box, and the sheet where the coach ticks them.

export function StaffPickerBar({ picked, onOpen, onChange }) {
  return (
    <div className="mb-2 flex flex-wrap items-center gap-1.5">
      <button type="button" onClick={onOpen}
        className="text-xs font-semibold rounded-full border border-pool-600 bg-pool-800 text-pool-300 hover:text-pool-100 px-3 py-1.5">
        {picked.length ? 'Change' : 'Ask the staff'}
      </button>
      {picked.map(role => (
        <button key={role} type="button" onClick={() => onChange(toggleStaff(picked, role))}
          aria-label={`Take ${staffLabel(role)} out`}
          className="flex items-center gap-1.5 text-xs rounded-full border bg-pool-800 text-pool-100 pl-2.5 pr-2 py-1.5"
          style={{ borderColor: `${staffStyle(role).colour}99` }}>
          <span className="w-2 h-2 rounded-full" style={{ background: staffStyle(role).colour }} aria-hidden="true" />
          {staffStyle(role).name}
          <span className="text-pool-500" aria-hidden="true">×</span>
        </button>
      ))}
    </div>
  )
}

export default function StaffPicker({ picked, onChange, onClose }) {
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center" role="dialog" aria-modal="true" aria-label="Ask the staff">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/60 cursor-default" onClick={onClose} />
      <div className="relative w-full max-w-lg bg-pool-800 border-t border-pool-600 rounded-t-2xl max-h-[80dvh] flex flex-col safe-bottom">
        <div className="px-4 pt-4 pb-2">
          <h2 className="text-base font-semibold">Ask the staff</h2>
          <p className="text-xs text-pool-400 mt-0.5">
            {picked.length ? 'The first answers in full; the others add to it if they have something.' : 'Nobody ticked: whoever it suits answers.'}
          </p>
        </div>
        <div className="overflow-y-auto overscroll-contain px-2 py-1">
          {STAFF_ORDER.map(role => {
            const on = picked.includes(role)
            return (
              <button key={role} type="button" role="checkbox" aria-checked={on}
                onClick={() => onChange(toggleStaff(picked, role))}
                className={`w-full flex items-center gap-3 rounded-xl px-3 py-2.5 text-left ${on ? 'bg-pool-700' : 'hover:bg-pool-700/50'}`}>
                <StaffAvatar role={role} size={32} />
                <span className="flex-1 min-w-0">
                  <span className="block text-sm text-pool-100">{staffLabel(role)}</span>
                  <span className="block text-xs text-pool-500">{STAFF_COVERS[role]}</span>
                </span>
                <span aria-hidden="true"
                  className={`w-5 h-5 shrink-0 rounded-md border flex items-center justify-center text-xs ${on ? 'bg-accent-600 border-accent-500 text-on-accent' : 'border-pool-600'}`}>
                  {on ? '✓' : ''}
                </span>
              </button>
            )
          })}
        </div>
        <div className="flex gap-2 px-4 py-3 border-t border-pool-700/70">
          <button type="button" onClick={() => onChange(picked.length === STAFF_ORDER.length ? [] : STAFF_ORDER)}
            className="px-4 py-2.5 text-sm text-pool-300 border border-pool-600 rounded-xl">
            {picked.length === STAFF_ORDER.length ? 'Nobody' : 'Everyone'}
          </button>
          <button type="button" onClick={onClose} className="flex-1 bg-accent-600 text-on-accent hover:bg-accent-500 rounded-xl py-2.5 text-sm font-semibold">
            Done
          </button>
        </div>
      </div>
    </div>
  )
}
