import { useEffect, useMemo, useState } from 'react'
import {
  Play,
  Pause,
  SkipBack,
  SkipForward,
  ChevronLeft,
  ChevronRight,
  Radio
} from 'lucide-react'

export type ReplayPoint = {
  agent_id: string
  name: string
  x: number
  y: number
  version: number
  cursor: number
  created_at: string
  kind: string
}

type Props = {
  history: ReplayPoint[]
  agentId: string
  onPosition: (point: ReplayPoint | null) => void
}

export function HistoryReplay({
  history,
  agentId,
  onPosition
}: Props) {
  const [snapshot, setSnapshot] = useState<ReplayPoint[]>([])
  const [index, setIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)

  const available = useMemo(() =>
    history
      .filter(point => point.agent_id === agentId)
      .sort((a, b) => a.cursor - b.cursor),
    [history, agentId]
  )

  const active = snapshot.length > 0
  const point = snapshot[index]

  function startReplay() {
    if (!available.length) return

    setSnapshot([...available])
    setIndex(0)
    setPlaying(true)
  }

  function stopReplay() {
    setPlaying(false)
    setSnapshot([])
    setIndex(0)
  }

  function seek(next: number) {
    setPlaying(false)
    setIndex(
      Math.max(0, Math.min(snapshot.length - 1, next))
    )
  }

  useEffect(() => {
    onPosition(point ?? null)
  }, [point, onPosition])

  useEffect(() => {
    if (!playing || !snapshot.length) return

    const timer = window.setTimeout(() => {
      if (index >= snapshot.length - 1) {
        setPlaying(false)
      } else {
        setIndex(value => value + 1)
      }
    }, 1000 / speed)

    return () => window.clearTimeout(timer)
  }, [playing, index, speed, snapshot.length])

  return (
    <div className="history-replay">
      <div className="replay-heading">
        <span>HISTORICAL OBSERVATION</span>

        <span data-active={active}>
          {active ? 'REPLAY' : 'LIVE'}
        </span>
      </div>

      {!active ? (
        <div className="replay-start">
          <span>
            {available.length} available position records
          </span>

          <button
            disabled={!available.length}
            onClick={startReplay}
          >
            <Play size={15} />
            Start replay
          </button>
        </div>
      ) : (
        <>
          <div className="replay-record">
            <strong>{point?.name}</strong>

            <span>
              RECORD {index + 1} / {snapshot.length}
            </span>
          </div>

          <input
            className="replay-slider"
            type="range"
            min={0}
            max={snapshot.length - 1}
            value={index}
            aria-label="Historical position record"
            onChange={event => seek(Number(event.target.value))}
          />

          <div className="replay-controls">
            <button aria-label="First record" onClick={() => seek(0)}>
              <SkipBack size={16} />
            </button>

            <button aria-label="Previous record" onClick={() => seek(index - 1)}>
              <ChevronLeft size={16} />
            </button>

            <button
              className="replay-play"
              aria-label={playing ? 'Pause' : 'Play'}
              onClick={() => {
                if (!playing && index === snapshot.length - 1) {
                  setIndex(0)
                }
                setPlaying(value => !value)
              }}
            >
              {playing ? <Pause size={18} /> : <Play size={18} />}
            </button>

            <button aria-label="Next record" onClick={() => seek(index + 1)}>
              <ChevronRight size={16} />
            </button>

            <button
              aria-label="Last record"
              onClick={() => seek(snapshot.length - 1)}
            >
              <SkipForward size={16} />
            </button>
          </div>

          <div className="replay-speeds">
            {[1, 2, 4, 8].map(value => (
              <button
                key={value}
                aria-pressed={speed === value}
                onClick={() => setSpeed(value)}
              >
                {value}x
              </button>
            ))}
          </div>

          {point && (
            <div className="replay-details">
              <span>POSITION: {point.x}, {point.y}</span>
              <span>VERSION: {point.version}</span>
              <time>
                {new Date(point.created_at).toISOString()}
              </time>
            </div>
          )}

          <button
            className="replay-live"
            onClick={stopReplay}
          >
            <Radio size={15} />
            Return to live
          </button>
        </>
      )}
    </div>
  )
}
