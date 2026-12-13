import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

// Tables the app built from its own data and put under a staff reply: a
// gala's schedule, results, PBs, attendance... The staff only comment on
// them, so what is shown here is exactly what the app holds.
export default function ReplyPanels({ panels }) {
  if (!panels?.length) return null
  return (
    <div className="space-y-2 pl-1">
      {panels.map((panel, i) => (
        panel.kind === 'message'
          ? <MessagePanel key={i} panel={panel} />
          : <TablePanel key={i} panel={panel} />
      ))}
    </div>
  )
}

function TablePanel({ panel }) {
  const navigate = useNavigate()
  const [open, setOpen] = useState(true)
  const rowCount = (panel.sections || []).reduce((n, s) => n + (s.rows?.length || 0), 0)
  return (
    <div className="bg-pool-800 border border-pool-600 rounded-xl overflow-hidden max-w-full">
      <button type="button" onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 text-left">
        <span className="text-xs font-semibold text-pool-100">{panel.title}</span>
        <span className="text-[11px] text-pool-400 shrink-0">{open ? 'Hide' : `Show${rowCount ? ` (${rowCount})` : ''}`}</span>
      </button>
      {open && (
        <div className="px-3 pb-3 space-y-3">
          {(panel.sections || []).map((section, si) => (
            <div key={si}>
              {section.heading && (
                <p className="text-[11px] font-semibold uppercase tracking-wide text-pool-400 mb-1">{section.heading}</p>
              )}
              <div className="overflow-x-auto">
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="text-left text-pool-400 border-b border-pool-600">
                      {section.columns.map((c, ci) => <th key={ci} className="py-1 pr-3 font-medium whitespace-nowrap">{c}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {section.rows.map((row, ri) => (
                      <tr key={ri} className="border-b border-pool-700/60 text-pool-200 align-top">
                        {row.map((cell, ci) => (
                          <td key={ci} className={`py-1 pr-3 ${ci === 0 ? 'whitespace-nowrap' : ''} tabular-nums`}>
                            {cell === 'PB' ? <span className="text-emerald-300 font-semibold">PB</span> : cell}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
          {(panel.notes || []).map((note, ni) => (
            <p key={ni} className="text-[11px] text-pool-400">{note}</p>
          ))}
          {panel.link && (
            <button type="button" onClick={() => navigate(panel.link.to)}
              className="text-xs font-semibold text-accent-300 hover:text-accent-200">
              {panel.link.label} →
            </button>
          )}
        </div>
      )}
    </div>
  )
}

function MessagePanel({ panel }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(panel.text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className="bg-pool-800 border border-pool-600 rounded-xl px-3 py-2 max-w-full">
      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="text-xs font-semibold text-pool-100">{panel.title}</span>
        <button type="button" onClick={copy}
          className="text-xs font-semibold bg-accent-900/40 border border-accent-700/60 text-accent-200 rounded-lg px-3 py-1">
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <p className="text-xs text-pool-200 whitespace-pre-wrap leading-relaxed">{panel.text}</p>
      <p className="text-[11px] text-pool-500 mt-1">A draft for you to send yourself — nothing is sent from the app.</p>
    </div>
  )
}
