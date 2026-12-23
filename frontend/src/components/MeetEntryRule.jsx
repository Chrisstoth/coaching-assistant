// Who can enter a meet: open, qualifying times, para swimmers only, or swimmers the coach picks.
export const ENTRY_RULES = [
  ['open', 'Open'],
  ['qualifying', 'Qualifying times'],
  ['para', 'Para only'],
  ['selected', 'Selected'],
]

export const ENTRY_RULE_LABELS = {
  qualifying: 'Qualifying times needed',
  para: 'Para swimmers only',
  selected: 'Selected swimmers only',
}

const NOTE_HINT = {
  qualifying: 'Which times? e.g. County QTs, 2026 list',
  para: 'Anything else, e.g. S1-S10 only',
  selected: 'Who picks, e.g. invited by the county',
}

export function EntryRulePicker({ rule, note, onChange }) {
  const current = rule || 'open'
  return (
    <div>
      <p className="text-xs text-pool-400 mb-1">Who can enter</p>
      <div className="flex rounded-xl overflow-hidden border border-pool-600 text-xs font-semibold">
        {ENTRY_RULES.map(([v, l]) => (
          <button key={v} type="button" onClick={() => onChange({ rule: v, note: v === 'open' ? '' : note })}
            className={`flex-1 py-2.5 px-1 ${current === v ? 'bg-accent-600 text-on-accent' : 'bg-pool-700 text-pool-400'}`}>
            {l}
          </button>
        ))}
      </div>
      {current !== 'open' && (
        <input value={note || ''} placeholder={NOTE_HINT[current]} maxLength={200}
          onChange={e => onChange({ rule: current, note: e.target.value })}
          className="mt-2 w-full bg-pool-700 rounded-lg px-3 py-2 text-sm border border-pool-600 focus:border-accent-500 focus:outline-none" />
      )}
      {current === 'qualifying' && (
        <p className="text-[11px] text-pool-500 mt-1">Load the qualifying times on the meet and the app checks who has made one.</p>
      )}
      {current === 'para' && (
        <p className="text-[11px] text-pool-500 mt-1">Swimmers with a para class on their profile can enter, and only they see it on the swimmer side.</p>
      )}
    </div>
  )
}

// the chip on a meet: nothing for an open meet
export function EntryRuleChip({ meet, small }) {
  const label = ENTRY_RULE_LABELS[meet.entry_rule]
  if (!label) return null
  return (
    <span className={`text-xs rounded ${small ? 'px-2' : 'px-2.5'} py-0.5 bg-pool-700 text-pool-200`} title={meet.entry_note || label}>
      {small ? { qualifying: 'QTs', para: 'Para', selected: 'Selected' }[meet.entry_rule] : label}
    </span>
  )
}
