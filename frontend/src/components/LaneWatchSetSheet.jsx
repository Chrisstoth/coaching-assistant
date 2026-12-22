import { useMemo, useState } from 'react'
import { fmtTime } from '../notation/core.js'
import { MAX_WATCHES, buildProgram, defaultWatches, fileName, programSeconds, routeOf, setRows, stepText, watchFile } from '../notation/watchExport.js'

/* Send one set to the LaneWatch stopwatch as a file: one watch per route
   through the set. Where a line has a 1st and a 2nd time, each watch picks one,
   line by line. The file is downloaded, or shared to another phone, and
   imported in the stopwatch (hold + → Import Set). */
export default function LaneWatchSetSheet({ session, blockId, groupId, onClose }) {
  const block = (session.blocks || []).find(b => b.id === blockId)
  const [watches, setWatches] = useState(() => (block ? defaultWatches(session, block, groupId) : []))
  const [done, setDone] = useState('')
  const rows = useMemo(() => (block ? setRows(block) : []), [block])
  const programs = useMemo(() => (block ? watches.map(w => buildProgram(block, routeOf(w))) : []), [block, watches])

  if (!block) return null
  const anyChoice = rows.some(r => r.choice)
  const skipped = [...new Set(programs.flatMap(p => p.skipped))]
  const empty = programs.every(p => !p.steps.length)

  const rename = (i, name) => setWatches(ws => ws.map((w, j) => (j === i ? { ...w, name } : w)))
  const remove = i => setWatches(ws => ws.filter((_, j) => j !== i))
  const add = () => setWatches(ws => [...ws, { name: `Watch ${ws.length + 1}`, all: 1, lane: {} }])
  const flip = (i, id) => setWatches(ws => ws.map((w, j) => (j === i ? { ...w, lane: { ...w.lane, [id]: routeOf(w)(id) === 1 ? 2 : 1 } } : w)))

  const file = () => {
    const json = JSON.stringify(watchFile(session, block, watches), null, 1)
    return new File([json], fileName(block), { type: 'application/json' })
  }
  const download = () => {
    const f = file(), url = URL.createObjectURL(f), a = document.createElement('a')
    a.href = url; a.download = f.name; document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
    setDone(`Saved ${f.name}. In LaneWatch, hold the + button, choose Import Set and pick it.`)
  }
  const canShare = typeof navigator !== 'undefined' && navigator.canShare && (() => { try { return navigator.canShare({ files: [file()] }) } catch { return false } })()
  const share = async () => {
    try {
      await navigator.share({ files: [file()], title: `${block.name || 'Set'} for LaneWatch` })
      setDone('Sent. On that phone, open LaneWatch, hold the + button and choose Import Set.')
    } catch (e) { if (e && e.name !== 'AbortError') setDone('Sharing did not work here. Use Download instead.') }
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-end bg-black/55" onClick={onClose}>
      <div className="w-full max-w-lg mx-auto bg-pool-900 border-t border-pool-700 rounded-t-md px-4 pt-4 pb-6 space-y-3 max-h-[88vh] overflow-y-auto text-xs"
        onClick={e => e.stopPropagation()} role="dialog" aria-label="Send to LaneWatch stopwatch">
        <div>
          <p className="text-sm font-semibold text-pool-100">Send <span className="text-teal-300">{block.name || 'this set'}</span> to the stopwatch</p>
          <p className="text-pool-400 mt-0.5">
            One watch for each group on its own clock.{anyChoice ? ' Where a line has two times, tap a time to swap that watch between the 1st and 2nd.' : ''}
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className="text-left font-normal text-pool-500 pb-1 pr-2">Set</th>
                {watches.map((w, i) => (
                  <th key={i} className="pb-1 px-1 align-bottom">
                    <div className="flex items-center gap-1">
                      <input value={w.name} onChange={e => rename(i, e.target.value)} aria-label={`Watch ${i + 1} name`}
                        className="w-24 min-w-0 bg-pool-800 border border-pool-700 rounded px-1.5 py-1 text-pool-100 font-semibold" />
                      {watches.length > 1 && (
                        <button type="button" onClick={() => remove(i)} className="text-pool-500 px-1" aria-label={`Remove ${w.name}`}>×</button>
                      )}
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r.id} className="border-t border-pool-800">
                  <td className={`py-1.5 pr-2 ${r.round ? 'text-pool-400 font-semibold' : 'text-pool-200'}`} style={{ paddingLeft: r.depth * 12 }}>{r.text}</td>
                  {watches.map((w, i) => {
                    if (r.round) return <td key={i} />
                    if (!r.choice) return <td key={i} className="px-1 font-mono text-pool-400">{r.t1}</td>
                    const lane = routeOf(w)(r.id)
                    return (
                      <td key={i} className="px-1">
                        <button type="button" onClick={() => flip(i, r.id)} aria-label={`${w.name}: ${lane === 1 ? '1st' : '2nd'} time on ${r.text}. Tap to swap.`}
                          className="font-mono rounded border border-pool-600 bg-pool-800 px-2 py-1 text-pool-100">
                          {lane === 1 ? r.t1 : r.t2}<span className="ml-1 text-[10px] text-pool-500">{lane === 1 ? '1st' : '2nd'}</span>
                        </button>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {watches.length < MAX_WATCHES && (
          <button type="button" onClick={add} className="text-accent-400 font-semibold">+ Another watch</button>
        )}

        <div className="space-y-2">
          <p className="text-pool-400">What each watch will show beside its clock:</p>
          {watches.map((w, i) => (
            <div key={i} className="bg-pool-800 border border-pool-700 rounded px-3 py-2">
              <p className="font-semibold text-pool-100">{w.name || `Watch ${i + 1}`}
                <span className="font-normal text-pool-400"> · {programs[i].rounds > 1 ? `${programs[i].rounds} rounds · ` : ''}{fmtTime(programSeconds(programs[i]))}</span></p>
              {programs[i].steps.length
                ? <ol className="mt-1 font-mono text-pool-200 space-y-0.5">{programs[i].steps.map((s, k) => <li key={k}>{stepText(s)}</li>)}</ol>
                : <p className="mt-1 text-pool-500">Nothing to time.</p>}
            </div>
          ))}
          {programs.some(p => p.steps.some(s => s.approx)) && (
            <p className="text-pool-400">~ is a rest set on an estimated clock: the swim estimate plus the rest.</p>
          )}
          {skipped.length > 0 && (
            <p className="text-amber-300">Left out, no turnaround to time: {skipped.join(', ')}. Give it a send-off or an estimate (~1:20) to include it.</p>
          )}
        </div>

        {done && <p className="text-teal-300">{done}</p>}
        <div className="flex gap-2 justify-end">
          <button type="button" onClick={onClose} className="px-3 py-1.5 text-pool-400">Close</button>
          {canShare && (
            <button type="button" onClick={share} disabled={empty} className="px-3 py-1.5 rounded border border-pool-600 text-pool-100 font-semibold disabled:opacity-40">Share</button>
          )}
          <button type="button" onClick={download} disabled={empty} className="px-3 py-1.5 rounded bg-accent-600 text-on-accent font-semibold disabled:opacity-40">Download</button>
        </div>
      </div>
    </div>
  )
}
