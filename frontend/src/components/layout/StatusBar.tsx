import { useEffect, useState } from 'react'

type StatusBarProps = {
  connected: boolean
  inhabitants?: number
  recent?: number
  events?: number
}

export function StatusBar({
  connected,
  inhabitants,
  recent,
  events
}: StatusBarProps) {
  const [now, setNow] = useState(new Date())

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNow(new Date())
    }, 1000)

    return () => window.clearInterval(timer)
  }, [])

  const utc = now.toISOString().slice(11, 19)

  return (
    <div className="observatory-statusbar">

      <div className="statusbar-connection">
        <span
          className={`statusbar-dot ${connected ? 'online' : 'offline'}`}
        />
        {connected ? 'API ONLINE' : 'API NOT SYNCHRONIZED'}
      </div>

      <div className="statusbar-metric">
        <span>INHABITANTS</span>
        <strong>{inhabitants?.toString().padStart(3, '0') ?? '---'}</strong>
      </div>

      <div className="statusbar-metric">
        <span>RECENT</span>
        <strong>{recent?.toString().padStart(3, '0') ?? '---'}</strong>
      </div>

      <div className="statusbar-metric">
        <span>EVENTS</span>
        <strong>{events?.toLocaleString('en-US') ?? '---'}</strong>
      </div>

      <div className="statusbar-spacer" />

      {!connected && inhabitants !== undefined && (
        <span className="statusbar-stale">LAST KNOWN DATA</span>
      )}

      <span className="statusbar-mode">PUBLIC OBSERVATORY</span>

      <time className="statusbar-clock">
        {utc} UTC
      </time>

    </div>
  )
}
