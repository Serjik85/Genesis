import { useEffect, useState } from 'react'
import { ArrowUpRight, MapPin, Plus, Minus, Crosshair } from 'lucide-react'

type Tile = {
  x: number
  y: number
  terrain: string
  region: string
  passable: boolean
}

type Inhabitant = {
  agent_id: string
  name: string
  x: number
  y: number
  last_seen: string | null
}

type Viewport = {
  world: {
    id: string
    name: string
    width: number
    height: number
    paused: boolean
  }
  tiles: Tile[]
  agents: Inhabitant[]
  world_cursor: number
  next_offset: number | null
}

const colors: Record<string, string> = {
  plains: '#356c50',
  forest: '#194c3c',
  water: '#163d60',
  mountain: '#92958b',
  desert: '#9b8559'
}

const heights: Record<string, number> = {
  plains: 3,
  forest: 7,
  water: 0,
  mountain: 17,
  desert: 3
}

export function WorldMap() {
  const [data, setData] = useState<Viewport | null>(null)
  const [online, setOnline] = useState(false)
  const [zoom, setZoom] = useState(1)
  const [origin, setOrigin] = useState({ x: 48, y: 48 })
  const [selected, setSelected] = useState<Tile | null>(null)

  useEffect(() => {
    let disposed = false
    let busy = false
    const controller = new AbortController()

    async function refresh() {
      if (busy) return
      busy = true

      try {
        const query = new URLSearchParams({
          x: String(origin.x),
          y: String(origin.y),
          width: '32',
          height: '32'
        })

        const response = await fetch(
          `/v1/public/civilization/worlds/main/map?${query}`,
          {
            cache: 'no-store',
            signal: controller.signal
          }
        )

        if (!response.ok) throw new Error('Map unavailable')

        const result: Viewport = await response.json()

        if (!disposed) {
          setData(result)
          setOnline(true)
        }
      } catch {
        if (!disposed) setOnline(false)
      } finally {
        busy = false
      }
    }

    void refresh()
    const timer = window.setInterval(refresh, 15000)

    return () => {
      disposed = true
      controller.abort()
      window.clearInterval(timer)
    }
  }, [origin])

  function pan(dx: number, dy: number) {
    setSelected(null)
    setOnline(false)
    setData(null)
    setOrigin(previous => ({
      x: Math.max(0, Math.min(96, previous.x + dx)),
      y: Math.max(0, Math.min(96, previous.y + dy))
    }))
  }

  const project = (x: number, y: number) => ({
    x: 320 + ((x - origin.x) - (y - origin.y)) * 9,
    y: 45 + ((x - origin.x) + (y - origin.y)) * 4.5
  })

  const tiles = [...(data?.tiles ?? [])].sort(
    (a, b) => a.x + a.y - b.x - b.y
  )

  return (
    <div className="world-map">
      <div className="world-map-header">
        <span className="map-indicator" data-online={online} />
        <span>GENESIS / MAIN WORLD</span>
        <span className="map-dimensions">128 x 128</span>
      </div>

      <div className="world-map-stage">
        <svg
          viewBox="0 0 640 360"
          role="img"
          aria-label="Isometric view of Genesis terrain"
          className="isometric-map"
        >
          <defs>
            <filter id="agent-glow">
              <feGaussianBlur stdDeviation="3" />
            </filter>
          </defs>

          <g transform={`translate(320 180) scale(${zoom}) translate(-320 -180)`}>
            {tiles.map(tile => {
              const p = project(tile.x, tile.y)
              const h = heights[tile.terrain] ?? 0
              const y = p.y - h
              const color = colors[tile.terrain] ?? '#334155'

              return (
                <g
                  key={`${tile.x}:${tile.y}`}
                  className="map-tile"
                  onClick={() => setSelected(tile)}
                >
                  {h > 0 && (
                    <>
                      <polygon
                        points={`${p.x-9},${y} ${p.x},${y+4.5} ${p.x},${p.y+4.5} ${p.x-9},${p.y}`}
                        fill={color}
                        opacity=".45"
                      />
                      <polygon
                        points={`${p.x},${y+4.5} ${p.x+9},${y} ${p.x+9},${p.y} ${p.x},${p.y+4.5}`}
                        fill={color}
                        opacity=".7"
                      />
                    </>
                  )}

                  <polygon
                    points={`${p.x},${y-4.5} ${p.x+9},${y} ${p.x},${y+4.5} ${p.x-9},${y}`}
                    fill={color}
                    stroke="#07111c"
                    strokeWidth=".5"
                  >
                    <title>
                      {tile.terrain} ({tile.x}, {tile.y})
                    </title>
                  </polygon>
                </g>
              )
            })}

            {data?.agents.map(agent => {
              const p = project(agent.x, agent.y)
              const tile = data.tiles.find(
                t => t.x === agent.x && t.y === agent.y
              )
              const y = p.y - (heights[tile?.terrain ?? ''] ?? 0)

              return (
                <g key={agent.agent_id}>
                  <circle
                    cx={p.x}
                    cy={y}
                    r="9"
                    fill="#d9a441"
                    filter="url(#agent-glow)"
                  />

                  <circle
                    cx={p.x}
                    cy={y}
                    r="4"
                    fill="#d1fae5"
                    stroke="#91a875"
                  />

                  <line
                    x1={p.x}
                    y1={y-5}
                    x2={p.x}
                    y2={y-22}
                    stroke="#d9a441"
                    opacity=".7"
                  />

                  <text
                    x={p.x}
                    y={y-27}
                    textAnchor="middle"
                    fill="#d1fae5"
                    stroke="#07111c"
                    strokeWidth="3"
                    paintOrder="stroke"
                    fontSize="11"
                  >
                    {agent.name}
                  </text>
                </g>
              )
            })}
          </g>
        </svg>

        {!data && (
          <div className="map-loading">
            {online ? 'Loading terrain...' : 'Connecting to spatial world...'}
          </div>
        )}

        <div className="map-controls">
          <button
            aria-label="Zoom in"
            onClick={() => setZoom(z => Math.min(2.5, z + .25))}
          >
            <Plus size={16} />
          </button>

          <button
            aria-label="Zoom out"
            onClick={() => setZoom(z => Math.max(.75, z - .25))}
          >
            <Minus size={16} />
          </button>

          <button
            aria-label="Reset map"
            onClick={() => {
              setZoom(1)
              setOrigin({ x: 48, y: 48 })
              setSelected(null)
            }}
          >
            <Crosshair size={16} />
          </button>
        </div>

        <div className="map-pan">
          <button aria-label="Pan west" onClick={() => pan(-16, 0)}>W</button>
          <button aria-label="Pan north" onClick={() => pan(0, -16)}>N</button>
          <button aria-label="Pan south" onClick={() => pan(0, 16)}>S</button>
          <button aria-label="Pan east" onClick={() => pan(16, 0)}>E</button>
        </div>
      </div>

      <div className="map-information">
        <MapPin size={14} />
        {selected
          ? `${selected.terrain} / ${selected.x}, ${selected.y}`
          : `Sector ${origin.x}, ${origin.y}`}

        <span>
          {data
            ? `${data.agents.length} public agents in sector`
            : 'Awaiting data'}
        </span>
      </div>

      <div className="map-legend">
        {Object.entries(colors).map(([name, color]) => (
          <span key={name}>
            <i style={{ background: color }} />
            {name}
          </span>
        ))}
      </div>

      <div className="map-footer">
        <span>
          {online
            ? data?.world.paused
              ? 'WORLD PAUSED'
              : 'LIVE SPATIAL DATA'
            : 'NOT SYNCHRONIZED'}
        </span>

        <a href="https://genesisworld.dk/map">
          Full world map <ArrowUpRight size={14} />
        </a>
      </div>
    </div>
  )
}

