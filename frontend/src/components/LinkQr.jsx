import { useEffect, useState } from 'react'

/** A link as a QR code to scan with a phone camera. Drawn here in the browser: the
 * link is a one-time sign-in, so it's never sent to a QR service. */
export default function LinkQr({ url, label, size = 220 }) {
  const [src, setSrc] = useState('')
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let live = true
    setSrc('')
    setFailed(false)
    import('qrcode')
      .then(QR => QR.toDataURL(url, { width: size * 2, margin: 2, errorCorrectionLevel: 'M', color: { dark: '#000000', light: '#ffffff' } }))
      .then(data => { if (live) setSrc(data) })
      .catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [url, size])

  if (failed) return <p className="text-xs text-pool-400">Couldn&apos;t draw the QR code. The link still works.</p>
  return (
    <figure className="flex flex-col items-center gap-1.5">
      {src
        ? <img src={src} width={size} height={size} alt={label || 'QR code for the sign-in link'} className="bg-white p-1" style={{ imageRendering: 'pixelated' }} />
        : <span className="bg-pool-700 animate-pulse" style={{ width: size, height: size }} />}
      <figcaption className="text-[11px] text-pool-400 text-center">Scan with the phone&apos;s camera to open the link</figcaption>
    </figure>
  )
}
