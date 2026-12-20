// tone: 'auto' shows the ink mark on paper and the white one in dark mode;
// 'light' is always white (for blue or dark surfaces), 'ink' always ink.
export function LaneWatchMark({ className = '', tone = 'auto', label = 'LaneWatch' }) {
  if (tone === 'auto') {
    return (
      <>
        <img src="/lanewatch-mark-ink.png" alt={label} className={`lanewatch-mark lanewatch-mark--on-paper ${className}`} draggable="false" />
        <img src="/lanewatch-mark.png" alt={label} className={`lanewatch-mark lanewatch-mark--on-dark ${className}`} draggable="false" />
      </>
    )
  }
  const source = tone === 'ink' ? '/lanewatch-mark-ink.png' : '/lanewatch-mark.png'

  return (
    <img
      src={source}
      alt={label}
      className={`lanewatch-mark ${className}`}
      draggable="false"
    />
  )
}

export function LaneWatchWordmark({ className = '', tone = 'auto', markClassName = '' }) {
  return (
    <span className={`lanewatch-wordmark lanewatch-wordmark--${tone} ${className}`}>
      <LaneWatchMark
        className={markClassName}
        tone={tone === 'ink' ? 'ink' : tone === 'light' ? 'light' : 'auto'}
        label=""
      />
      <span className="lanewatch-name">LANEWATCH</span>
      <span className="lanewatch-ai-badge">AI</span>
    </span>
  )
}

export function LaneWatchLockup({ className = '', compact = false }) {
  return (
    <div className={`lanewatch-lockup ${compact ? 'lanewatch-lockup--compact' : ''} ${className}`}>
      <LaneWatchMark className="lanewatch-lockup-mark" label="LaneWatch AI" />
      <div className="lanewatch-lockup-name">
        <span className="lanewatch-name">LANEWATCH</span>
        <span className="lanewatch-ai-badge">AI</span>
      </div>
      {!compact && <span className="lanewatch-descriptor">POOL-SIDE COACHING SYSTEM</span>}
    </div>
  )
}

export function LaneWatchAIButton({ active = false }) {
  return (
    <span className={`lanewatch-ai-button ${active ? 'is-active' : ''}`} aria-hidden="true">
      <span className="lanewatch-ai-button-glow" />
      <LaneWatchMark className="lanewatch-ai-button-mark" tone="light" label="" />
      <span className="lanewatch-ai-button-badge">AI</span>
    </span>
  )
}
