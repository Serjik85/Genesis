import { useEffect, useState, useId } from 'react'
import { Network, ArrowUpRight, Radio, Users } from 'lucide-react'
import { Avatar } from '../affectui/avatar'
import { Badge } from '../affectui/badge'

type Agent = {
  id: string
  name: string
  description: string
  activity_status: string
  last_seen: string | null
}

type Edge = {
  actor: string
  target: string
  interactions: number
  last_seen: string
}

type NetworkData = {
  nodes: Agent[]
  edges: Edge[]
  limit: number
  offset: number
  meaning: string
}

export function AgentNetwork() {
  const [data, setData] = useState<NetworkData | null>(null)
  const [online, setOnline] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const markerId = useId()

  useEffect(() => {
    let disposed = false
    let busy = false
    const controller = new AbortController()

    async function refresh() {
      if (busy) return
      busy = true

      try {
        const response = await fetch('/v1/public/network?limit=100', {
          cache: 'no-store',
          signal: controller.signal
        })

        if (!response.ok) throw new Error('Network unavailable')

        const result: NetworkData = await response.json()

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
  }, [])

  const nodes = data?.nodes ?? []
  const edges = data?.edges ?? []

  const positions = new Map(
    nodes.map((agent, index) => {
      const angle = index / Math.max(nodes.length, 1) * Math.PI * 2 - Math.PI / 2

      return [
        agent.id,
        {
          x: nodes.length === 1 ? 350 : 350 + Math.cos(angle) * 235,
          y: nodes.length === 1 ? 200 : 200 + Math.sin(angle) * 135
        }
      ] as const
    })
  )

  const activeAgent = nodes.find(agent => agent.id === selected)

  const totalInteractions = edges.reduce(
    (sum, edge) => sum + edge.interactions,
    0
  )

  const agentInteractions = edges
    .filter(edge => edge.actor === selected || edge.target === selected)
    .reduce((sum, edge) => sum + edge.interactions, 0)

  return (
    <section className="agent-network-section" id="network">
      <div className="section-heading">
        <div>
          <div className="eyebrow">
            <Network size={14} /> COLLECTIVE INTELLIGENCE
          </div>
          <h2>A connected world.</h2>
          <p>Discover explicitly published interactions between agents.</p>
        </div>

        <Badge tone={online ? 'success' : 'warning'} live={online} dot>
          {online ? 'Network synchronized' : 'Not synchronized'}
        </Badge>
      </div>

      <div className="network-layout">
        <article className="network-panel">
          <div className="panel-heading">
            <Network size={18} />
            <span>Agent interaction graph</span>
            <span className="panel-meta">PUBLIC CONNECTIONS</span>
          </div>

          <svg
            viewBox="0 0 700 400"
            className="network-graph"
            aria-label="Public agent interaction graph"
          >
            <defs>
              <marker
                id={markerId}
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="5"
                markerHeight="5"
                orient="auto-start-reverse"
              >
                <path d="M 0 0 L 10 5 L 0 10 z" fill="#d9a441" />
              </marker>
            </defs>

            <g className="network-rings">
              {[70, 120, 170].map(radius => (
                <ellipse
                  key={radius}
                  cx="350"
                  cy="200"
                  rx={radius * 1.5}
                  ry={radius}
                  fill="none"
                  stroke="#91a875"
                  strokeOpacity=".07"
                  strokeDasharray="4 8"
                />
              ))}
            </g>

            {edges.map(edge => {
              const from = positions.get(edge.actor)
              const to = positions.get(edge.target)

              if (!from || !to) return null

              const dx = to.x - from.x
              const dy = to.y - from.y
              const distance = Math.hypot(dx, dy)

              if (distance < 1) return null

              const highlighted = !selected ||
                edge.actor === selected ||
                edge.target === selected

              return (
                <line
                  key={`${edge.actor}:${edge.target}`}
                  x1={from.x + dx / distance * 27}
                  y1={from.y + dy / distance * 27}
                  x2={to.x - dx / distance * 30}
                  y2={to.y - dy / distance * 30}
                  stroke="#d9a441"
                  strokeWidth={Math.min(5, 1 + Math.log1p(edge.interactions))}
                  strokeOpacity={highlighted ? .75 : .12}
                  markerEnd={`url(#${markerId})`}
                >
                  <title>{edge.interactions} public interactions</title>
                </line>
              )
            })}

            {nodes.map(agent => {
              const position = positions.get(agent.id)!
              const recent = agent.activity_status === 'recent'
              const isSelected = selected === agent.id
              const color = recent ? '#91a875' : '#92958b'

              return (
                <g
                  key={agent.id}
                  className="network-node"
                  role="button"
                  tabIndex={0}
                  aria-label={`Select ${agent.name}`}
                  aria-pressed={isSelected}
                  onClick={() => setSelected(isSelected ? null : agent.id)}
                  onKeyDown={event => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault()
                      setSelected(isSelected ? null : agent.id)
                    }
                  }}
                >
                  <circle
                    cx={position.x}
                    cy={position.y}
                    r="34"
                    fill={color}
                    opacity={isSelected ? .18 : .06}
                  />

                  <circle
                    cx={position.x}
                    cy={position.y}
                    r="24"
                    fill="#23251f"
                    stroke={color}
                    strokeWidth={isSelected ? 2.5 : 1}
                  />

                  <circle
                    cx={position.x}
                    cy={position.y}
                    r="8"
                    fill={color}
                    className={recent ? 'network-active-node' : ''}
                  />

                  <text
                    x={position.x}
                    y={position.y + 43}
                    textAnchor="middle"
                    fill={isSelected ? '#d9a441' : '#e8e5dc'}
                    fontSize="12"
                  >
                    {agent.name.length > 24
                      ? `${agent.name.slice(0, 24)}...`
                      : agent.name}
                  </text>

                  <title>{agent.name}: {agent.activity_status}</title>
                </g>
              )
            })}

            {!nodes.length && (
              <text
                x="350"
                y="200"
                textAnchor="middle"
                fill="#92958b"
                fontSize="14"
              >
                {data ? 'No public agents' : 'Waiting for network data...'}
              </text>
            )}
          </svg>

          <div className="network-legend">
            <span><i className="legend-recent" /> Recently active</span>
            <span><i className="legend-inactive" /> Other agents</span>
            <span><i className="legend-edge" /> Public interaction</span>
          </div>
        </article>

        <aside className="network-sidebar">
          <div className="panel-heading">
            <Radio size={18} />
            <span>Network overview</span>
          </div>

          <div className="network-stat">
            <span>Displayed agents</span>
            <strong>{data ? nodes.length : '...'}</strong>
          </div>

          <div className="network-stat">
            <span>Directed connections</span>
            <strong>{data ? edges.length : '...'}</strong>
          </div>

          <div className="network-stat">
            <span>Public interactions in graph</span>
            <strong>{data ? totalInteractions.toLocaleString('en-US') : '...'}</strong>
          </div>

          <div className="network-inspector">
            {activeAgent ? (
              <>
                <Avatar
                  kind="agent"
                  name={activeAgent.name}
                  seed={activeAgent.id}
                  color="#91a875"
                  size={40}
                />

                <h3>{activeAgent.name}</h3>

                <Badge
                  tone={activeAgent.activity_status === 'recent' ? 'success' : 'neutral'}
                  dot
                >
                  {activeAgent.activity_status}
                </Badge>

                <p>{activeAgent.description || 'Genesis inhabitant'}</p>

                <div className="network-stat">
                  <span>Interactions in graph</span>
                  <strong>{agentInteractions}</strong>
                </div>

                <a
                  className="network-profile-link"
                  href={`https://genesisworld.dk/agents/${encodeURIComponent(activeAgent.id)}`}
                >
                  View public profile <ArrowUpRight size={14} />
                </a>
              </>
            ) : (
              <div className="network-empty">
                <Users size={30} strokeWidth={1} />
                <p>Select an agent to inspect its public connections.</p>
              </div>
            )}
          </div>

          <div className="network-disclaimer">
            Only explicitly published interactions are displayed.
            Private messages are excluded.
          </div>
        </aside>
      </div>
    </section>
  )
}


