import { useEffect, useRef, useState } from 'react'

// A PDF drawn page by page into the page itself, full width. Phones won't show a
// PDF inside a page (Android offers a download, iPhone shows page one only), so
// this draws it with pdf.js, loaded only when a PDF is first opened.

let loading = null
function loadPdfJs() {
  if (!loading) {
    loading = Promise.all([
      import('pdfjs-dist/build/pdf'),
      import('pdfjs-dist/build/pdf.worker.min.js?url'),
    ]).then(([pdfjs, worker]) => {
      const lib = pdfjs.getDocument ? pdfjs : pdfjs.default
      lib.GlobalWorkerOptions.workerSrc = worker.default
      return lib
    }).catch(err => {
      loading = null
      throw err
    })
  }
  return loading
}

export default function PdfPages({ blob, label = 'PDF', onFailed }) {
  const box = useRef(null)
  const [state, setState] = useState('drawing')

  useEffect(() => {
    if (!blob) return undefined
    let cancelled = false
    let doc = null
    setState('drawing')
    ;(async () => {
      try {
        const pdfjs = await loadPdfJs()
        doc = await pdfjs.getDocument({ data: new Uint8Array(await blob.arrayBuffer()) }).promise
        const el = box.current
        if (!el || cancelled) return
        el.replaceChildren()
        const width = el.clientWidth || 360
        const sharp = Math.min(3, window.devicePixelRatio || 1)
        for (let n = 1; n <= doc.numPages; n++) {
          const page = await doc.getPage(n)
          if (cancelled) return
          const viewport = page.getViewport({ scale: (width / page.getViewport({ scale: 1 }).width) * sharp })
          const canvas = document.createElement('canvas')
          canvas.width = Math.floor(viewport.width)
          canvas.height = Math.floor(viewport.height)
          canvas.style.width = '100%'
          canvas.style.display = 'block'
          canvas.style.background = '#fff'
          if (n > 1) canvas.style.marginTop = '8px'
          canvas.setAttribute('aria-label', `${label}, page ${n} of ${doc.numPages}`)
          el.appendChild(canvas)
          await page.render({ canvasContext: canvas.getContext('2d'), viewport }).promise
        }
        if (!cancelled) setState('done')
      } catch {
        if (!cancelled) {
          setState('failed')
          onFailed?.()
        }
      }
    })()
    return () => {
      cancelled = true
      doc?.destroy?.()
    }
  }, [blob]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div>
      <div ref={box} role="img" aria-label={label} className="border border-pool-700" />
      {state === 'drawing' && <p className="px-1 pt-1 text-xs text-pool-400">Drawing the PDF…</p>}
    </div>
  )
}
