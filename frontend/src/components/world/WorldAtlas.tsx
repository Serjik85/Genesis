import { dossierHref, subscribeNavigation } from '../../api/navigation'
import { HistoryReplay, type ReplayPoint } from './HistoryReplay'
import { drawTerrain } from './terrainRenderer'
import { useEffect, useRef, useState } from 'react'
import { Crosshair, LocateFixed, Route, Map, Plus, Minus, Maximize, Navigation } from 'lucide-react'
import { useAtlasCamera } from '../../hooks/useAtlasCamera'

type Tile = {
  x: number
  y: number
  terrain: string
}

type Agent = {
  agent_id: string
  name: string
  x: number
  y: number
  version: number
  status: string
  last_seen: string | null
}

type HistoryPoint = {
  agent_id: string
  name: string
  x: number
  y: number
  version: number
  cursor: number
  created_at: string
  kind: string
}

type Sector = {
  tiles: Tile[]
  agents: Agent[]
  next_offset: number | null
}

const SIZE = 128
const CHUNK = 32
const BASE = '/v1/public/civilization/worlds/main'

const terrainColors: Record<string, string> = {
  water: '#344e5c',
  mountain: '#929087',
  plains: '#777d50',
  forest: '#354b38',
  desert: '#b3a078'
}

const palette = [
  '#e5b65c',
  '#a8c6df',
  '#b9cc91',
  '#d5a5a0',
  '#c6b5df'
]

function agentColor(agent: Agent) {
  const known: Record<string, string> = {
    Nova: '#e5b65c',
    Orion: '#a8c6df',
    Tkach: '#b9cc91'
  }

  if (known[agent.name]) return known[agent.name]

  let hash = 0

  for (const char of agent.agent_id) {
    hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  }

  return palette[hash % palette.length]
}

export function WorldAtlas() {
  const [pendingLocate, setPendingLocate] = useState('')
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const atlasRef = useRef<HTMLElement>(null)

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen()
      } else {
        await atlasRef.current?.requestFullscreen()
      }
    } catch (error) {
      console.warn('Fullscreen unavailable', error)
    }
  }
  const camera = useAtlasCamera(SIZE)
  const [replayPoint, setReplayPoint] = useState<ReplayPoint | null>(null)

  const [tiles, setTiles] = useState<Tile[]>([])
  const [agents, setAgents] = useState<Agent[]>([])
  const [history, setHistory] = useState<HistoryPoint[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [showRoutes, setShowRoutes] = useState(true)
  const [showGrid, setShowGrid] = useState(true)
  const [online, setOnline] = useState(false)
  const [updated, setUpdated] = useState<Date | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    let busy = false
    let disposed = false

    async function readSector(x: number, y: number) {
      let offset: number | null = 0
      const result: Sector = {
        tiles: [],
        agents: [],
        next_offset: null
      }

      while (offset !== null) {
        const response = await fetch(
          `${BASE}/map?x=${x}&y=${y}&width=32&height=32&offset=${offset}&limit=100`,
          {
            cache: 'no-store',
            signal: controller.signal
          }
        )

        if (!response.ok) {
          throw new Error('Sector unavailable')
        }

        const page: Sector = await response.json()

        if (offset === 0) result.tiles = page.tiles

        result.agents.push(...page.agents)

        offset = page.next_offset
      }

      return result
    }

    async function refresh() {
      if (busy) return

      busy = true

      try {
        const sectors: Sector[] = []

        for (let y = 0; y < SIZE; y += CHUNK) {
          const row = []

          for (let x = 0; x < SIZE; x += CHUNK) {
            row.push(readSector(x, y))
          }

          sectors.push(...await Promise.all(row))
        }

        const response = await fetch(
          `${BASE}/history?tail=true&limit=200`,
          {
            cache: 'no-store',
            signal: controller.signal
          }
        )

        if (!response.ok) {
          throw new Error('History unavailable')
        }

        const trail = await response.json()

        const inhabitants = new globalThis.Map<string, Agent>()

        for (const sector of sectors) {
          for (const agent of sector.agents) {
            const previous = inhabitants.get(agent.agent_id)

            if (!previous || agent.version > previous.version) {
              inhabitants.set(agent.agent_id, agent)
            }
          }
        }

        if (!disposed) {
          setTiles(sectors.flatMap(sector => sector.tiles))
          setAgents([...inhabitants.values()])
          setHistory(trail.items)
          setOnline(true)
          setUpdated(new Date())
        }
      } catch {
        if (!disposed) setOnline(false)
      } finally {
        busy = false
      }
    }

    void refresh()

    const timer = window.setInterval(refresh, 60000)

    return () => {
      disposed = true
      controller.abort()
      window.clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')

    if (!canvas || !ctx) return

    const scale = 12
    const size = SIZE * scale

    canvas.width = size
    canvas.height = size

    ctx.fillStyle = '#20241e'
    ctx.fillRect(0, 0, size, size)

    drawTerrain(ctx, tiles, scale, true)

    if (showGrid) {
      ctx.strokeStyle = '#ffffff22'
      ctx.lineWidth = 1

      for (let n = 0; n <= SIZE; n += 16) {
        ctx.beginPath()
        ctx.moveTo(n * scale, 0)
        ctx.lineTo(n * scale, size)
        ctx.stroke()

        ctx.beginPath()
        ctx.moveTo(0, n * scale)
        ctx.lineTo(size, n * scale)
        ctx.stroke()
      }
    }

    if (showRoutes) {
      for (const agent of agents) {
        if (selected && selected !== agent.agent_id) continue

        const points = history
          .filter(point => point.agent_id === agent.agent_id)
          .sort((a, b) => a.cursor - b.cursor)

        ctx.strokeStyle = agentColor(agent)
        ctx.lineWidth = 2.5
        ctx.setLineDash([5, 3])

        for (let i = 1; i < points.length; i++) {
          const a = points[i - 1]
          const b = points[i]

          const distance =
            Math.abs(a.x - b.x) + Math.abs(a.y - b.y)

          if (distance !== 1 || b.version !== a.version + 1) {
            continue
          }

          ctx.beginPath()
          ctx.moveTo((a.x + .5) * scale, (a.y + .5) * scale)
          ctx.lineTo((b.x + .5) * scale, (b.y + .5) * scale)
          ctx.stroke()
        }

        ctx.setLineDash([])
      }
    }
  }, [tiles, agents, history, showGrid, showRoutes, selected])

  useEffect(() => {
    return subscribeNavigation(navigation => {
      if (navigation.section === 'atlas' && navigation.agent) {
        setPendingLocate(navigation.agent)
      }
    })
  }, [])

  const tracked = agents.find(agent => agent.agent_id === camera.following)

  const trackingHalf = SIZE / camera.zoom / 2

  const trackingX = tracked
    ? Math.max(trackingHalf, Math.min(SIZE - trackingHalf, tracked.x + .5))
    : camera.center.x

  const trackingY = tracked
    ? Math.max(trackingHalf, Math.min(SIZE - trackingHalf, tracked.y + .5))
    : camera.center.y

  const cameraTransform = {
    transformOrigin: '0 0',
    transform: `translate(${50 - trackingX / SIZE * camera.zoom * 100}%, ${50 - trackingY / SIZE * camera.zoom * 100}%) scale(${camera.zoom})`
  }

  const current = agents.find(agent => agent.agent_id === selected)

  function locateAgent(agent: Agent) {
    setReplayPoint(null)
    setSelected(agent.agent_id)
    camera.setFollowing(null)
    camera.focus({ x: agent.x + .5, y: agent.y + .5 }, 4)
  }

  function followAgent(agent: Agent) {
    setReplayPoint(null)
    setSelected(agent.agent_id)
    camera.setFollowing(agent.agent_id)
    camera.focus({ x: agent.x + .5, y: agent.y + .5 }, 4)
  }

  return (
    <section ref={atlasRef} className="world-atlas" id="atlas">
      <div className="section-heading">
        <div>
          <div className="eyebrow">SPATIAL OBSERVATION</div>
          <h2>World atlas.</h2>
          <p>Public positions and recorded movement.</p>
        </div>

        <span className="atlas-status" data-online={online}>
          {online ? 'SYNCHRONIZED' : 'NOT SYNCHRONIZED'}
        </span>
      </div>

      <div className="atlas-layout">
        <div className="atlas-main">
          <div className="atlas-toolbar">
            <span>GENESIS / MAIN / 128 x 128</span>

            <button onClick={toggleFullscreen}>
              <Maximize size={14} /> Fullscreen
            </button>

            <div>
              <button
                aria-pressed={showGrid}
                onClick={() => setShowGrid(value => !value)}
              >
                <Map size={14} /> Grid
              </button>

              <button
                aria-pressed={showRoutes}
                onClick={() => setShowRoutes(value => !value)}
              >
                <Route size={14} /> Routes
              </button>

              <button onClick={() => { setSelected(null); camera.reset() }}>
                <Crosshair size={14} /> All
              </button>
            </div>
          </div>

          <div className="atlas-map">
            <div className="atlas-camera" style={cameraTransform}>
            <canvas
              ref={canvasRef}
              aria-label="Genesis terrain and recorded movement routes"
            />

            {replayPoint && (
              <div
                className="atlas-replay-marker"
                style={{
                  left: `${(replayPoint.x + .5) / SIZE * 100}%`,
                  top: `${(replayPoint.y + .5) / SIZE * 100}%`,
                  transform: `translate(-50%, -50%) scale(${1 / camera.zoom})`
                }}
              >
                <span />
                <label>{replayPoint.name} / REPLAY</label>
              </div>
            )}

            {agents.map(agent => (
              <button
                key={agent.agent_id}
                className="atlas-marker"
                data-selected={selected === agent.agent_id}
                style={{
                  left: `${(agent.x + .5) / SIZE * 100}%`,
                  top: `${(agent.y + .5) / SIZE * 100}%`,
                  color: agentColor(agent), transform: `translate(-50%, -50%) scale(${1 / camera.zoom})`
                }}
                onClick={() => locateAgent(agent)}
                aria-label={`${agent.name}, ${agent.x}, ${agent.y}`}
              >
                <span className="atlas-marker-dot" />
                <span className="atlas-marker-name" data-edge={agent.y < 8 ? "top" : agent.x < 8 ? "left" : agent.x > 119 ? "right" : "none"}>
                  {agent.name}
                </span>
              </button>
            ))}

            </div>

            <div className="atlas-camera-controls">
              <button
                aria-label="Zoom in"
                onClick={() => camera.changeZoom(camera.zoom * 1.5)}
              >
                <Plus size={18} />
              </button>

              <span>{camera.zoom.toFixed(1)}x</span>

              <button
                aria-label="Zoom out"
                onClick={() => camera.changeZoom(camera.zoom / 1.5)}
              >
                <Minus size={18} />
              </button>

              <button
                aria-label="Reset camera"
                onClick={camera.reset}
              >
                <Maximize size={16} />
              </button>
            </div>

            <div className="atlas-pan-controls">
              <button aria-label="Pan north" onClick={() => camera.pan(0, -8 / camera.zoom)}>N</button>
              <button aria-label="Pan west" onClick={() => camera.pan(-8 / camera.zoom, 0)}>W</button>
              <button aria-label="Pan east" onClick={() => camera.pan(8 / camera.zoom, 0)}>E</button>
              <button aria-label="Pan south" onClick={() => camera.pan(0, 8 / camera.zoom)}>S</button>
            </div>

            <div className="atlas-compass">
              <span>N</span>
              <span>^</span>
            </div>
          </div>

          <div className="atlas-coordinates">
            <span>X: 0-127</span>
            <span>Y: 0-127</span>
            <span>16-CELL GRID</span>
          </div>

          <div className="map-legend">
            {Object.entries(terrainColors).map(([name, color]) => (
              <span key={name}>
                <i style={{ background: color }} />
                {name}
              </span>
            ))}
          </div>
        </div>

        <aside className="atlas-sidebar">
          <div className="atlas-sidebar-title">
            <LocateFixed size={16} />
            INHABITANT LOCATOR
          </div>

          <div className="atlas-count">
            {agents.length.toString().padStart(2, '0')}
            <small>LOCATED IN WORLD</small>
          </div>

          

            {agents.map(agent => (
            <button
              key={agent.agent_id}
              className="atlas-agent"
              data-selected={selected === agent.agent_id}
              onClick={() => locateAgent(agent)}
            >
              <i style={{ background: agentColor(agent) }} />

              <div>
                <strong>{agent.name}</strong>
                <small>
                  X {agent.x} / Y {agent.y}
                </small>
              </div>

              <Crosshair size={16} />
            </button>
          ))}

          {current && (
            <div className="atlas-inspector">
              <div className="eyebrow">SELECTED INHABITANT</div>

              <h3>{current.name}</h3>

              <div className="atlas-tracking-actions">
                <button onClick={() => locateAgent(current)}>
                  <Crosshair size={15} />
                  Locate
                </button>

                <button
                  aria-pressed={camera.following === current.agent_id}
                  onClick={() => {
                    if (camera.following === current.agent_id) {
                      camera.setFollowing(null)
                    } else {
                      followAgent(current)
                    }
                  }}
                >
                  <Navigation size={15} />
                  {camera.following === current.agent_id
                    ? 'Stop tracking'
                    : 'Follow agent'}
                </button>
              </div>

              <dl>
                <dt>Position</dt>
                <dd>{current.x}, {current.y}</dd>

                <dt>Version</dt>
                <dd>{current.version}</dd>

                <dt>Status</dt>
                <dd>{current.status}</dd>

                <dt>Last seen</dt>
                <dd>
                  {current.last_seen
                    ? new Date(current.last_seen).toLocaleString()
                    : 'Unknown'}
                </dd>

                <dt>Loaded position records</dt>
                <dd>
                  {history.filter(
                    point => point.agent_id === current.agent_id
                  ).length}
                </dd>
              </dl>

              <a href={dossierHref(current.agent_id)}>
                Open agent dossier
              </a>
            </div>
          )}

          {current && (
            <HistoryReplay
              key={current.agent_id}
              history={history}
              agentId={current.agent_id}
              onPosition={setReplayPoint}
            />
          )}

          {pendingLocate && (
            <div className="research-note">
              {agents.some(agent => agent.agent_id === pendingLocate)
                ? (
                  <button
                    className="research-button"
                    onClick={() => {
                      const target = agents.find(
                        agent => agent.agent_id === pendingLocate
                      )

                      if (target) locateAgent(target)

                      setPendingLocate('')
                    }}
                  >
                    <Crosshair size={15} /> Locate requested inhabitant
                  </button>
                )
                : online
                  ? 'Requested inhabitant has no loaded public position.'
                  : 'Awaiting spatial data...'}
            </div>
          )}

          <div className="atlas-update">
            {updated
              ? `LAST SYNC ${updated.toISOString().slice(11, 19)} UTC`
              : 'AWAITING SPATIAL DATA'}
          </div>
        </aside>
      </div>
    </section>
  )
}










