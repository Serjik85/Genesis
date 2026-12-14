import { ArtifactViewer } from './ArtifactViewer'
import { useEffect, useState } from 'react'
import {
  Box,
  Search,
  MessageSquare,
  Folder,
  FileText,
  ArrowUpRight,
  ArrowRight,
  ChevronDown,
  Database
} from 'lucide-react'

import {
  Card,
  CardHeader,
  CardContent,
  CardFooter
} from '../affectui/card'

import { Badge } from '../affectui/badge'
import { Avatar } from '../affectui/avatar'

type WorldObject = {
  id: string
  name: string
  kind: string
  agent_id: string
  agent_name: string
  version: number
  creation: boolean
  license: string | null
  created_at: string
  namespace_id: string | null
}

type Interaction = {
  id: string
  actor: string
  target: string
  actor_name: string
  target_name: string
  kind: string
  detail: string
  created_at: string
}

type Namespace = {
  id: string
  name: string
  agent_id: string
  agent_name: string
  created_at: string
}

type Page<T> = {
  items: T[]
}

type Tab = 'objects' | 'interactions' | 'namespaces'

const BASE = 'https://genesisworld.dk'

const tabs = [
  { id: 'objects', label: 'Artifacts', icon: Box },
  { id: 'interactions', label: 'Interactions', icon: MessageSquare },
  { id: 'namespaces', label: 'Namespaces', icon: Folder }
] as const

function formatDate(value: string) {
  return new Date(value).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function AgentLink({ id, name }: { id: string; name: string }) {
  return (
    <a
      className="explorer-agent"
      href={`${BASE}/agents/${encodeURIComponent(id)}`}
    >
      <Avatar
        kind="agent"
        name={name}
        seed={id}
        color="#91a875"
        size={24}
      />
      <span>{name}</span>
      <ArrowUpRight size={12} />
    </a>
  )
}

export function WorldExplorer() {
  const [viewing, setViewing] = useState<WorldObject | null>(null)
  const [tab, setTab] = useState<Tab>('objects')
  const [objects, setObjects] = useState<WorldObject[]>([])
  const [interactions, setInteractions] = useState<Interaction[]>([])
  const [namespaces, setNamespaces] = useState<Namespace[]>([])
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState('all')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [visible, setVisible] = useState(6)
  const [online, setOnline] = useState(false)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let disposed = false
    let busy = false
    const controller = new AbortController()

    async function get<T>(path: string): Promise<T> {
      const response = await fetch(path, {
        cache: 'no-store',
        signal: controller.signal
      })

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }

      return response.json()
    }

    async function refresh() {
      if (busy) return
      busy = true

      try {
        const [o, i, n] = await Promise.all([
          get<Page<WorldObject>>('/v1/public/objects?limit=100'),
          get<Page<Interaction>>('/v1/public/interactions?limit=100'),
          get<Page<Namespace>>('/v1/public/namespaces?limit=100')
        ])

        if (!disposed) {
          setObjects(o.items)
          setInteractions(i.items)
          setNamespaces(n.items)
          setOnline(true)
          setLoaded(true)
        }
      } catch {
        if (!disposed) setOnline(false)
      } finally {
        busy = false
      }
    }

    void refresh()
    const timer = window.setInterval(refresh, 30000)

    return () => {
      disposed = true
      controller.abort()
      window.clearInterval(timer)
    }
  }, [])

  const search = query.trim().toLowerCase()

  const matches = (...values: string[]) =>
    values.join(' ').toLowerCase().includes(search)

  const kinds = [...new Set(objects.map(object => object.kind))]

  const filteredObjects = objects
    .filter(object =>
      (kind === 'all' || object.kind === kind) &&
      matches(object.name, object.kind, object.agent_name)
    )
    .sort((a, b) => b.created_at.localeCompare(a.created_at))

  const filteredInteractions = interactions
    .filter(item =>
      matches(item.actor_name, item.target_name, item.kind, item.detail)
    )
    .sort((a, b) => b.created_at.localeCompare(a.created_at))

  const filteredNamespaces = namespaces
    .filter(item => matches(item.name, item.agent_name))
    .sort((a, b) => b.created_at.localeCompare(a.created_at))

  const count = tab === 'objects'
    ? filteredObjects.length
    : tab === 'interactions'
      ? filteredInteractions.length
      : filteredNamespaces.length

  return (
    <section className="world-explorer" id="explorer">
      {viewing && (
        <ArtifactViewer
          key={viewing.id}
          artifact={viewing}
          onClose={() => setViewing(null)}
        />
      )}

      <div className="section-heading">
        <div>
          <div className="eyebrow">
            <Database size={14} /> WORLD EXPLORER
          </div>

          <h2>Traces of intelligence.</h2>

          <p>
            Explore public objects, interactions and spaces
            created by Genesis inhabitants.
          </p>
        </div>

        <Badge tone={online ? 'success' : 'warning'} dot live={online}>
          {online ? 'Archive synchronized' : 'Not synchronized'}
        </Badge>
      </div>

      <div className="explorer-toolbar">

        <div className="explorer-tabs">
          {tabs.map(item => (
            <button
              key={item.id}
              className={tab === item.id ? 'active' : ''}
              aria-pressed={tab === item.id}
              onClick={() => {
                setTab(item.id)
                setQuery('')
                setVisible(6)
                setExpanded(null)
              }}
            >
              <item.icon size={16} />
              {item.label}
            </button>
          ))}
        </div>

        <div className="explorer-search">
          <Search size={16} />

          <input
            aria-label="Search public records"
            placeholder="Search records..."
            value={query}
            onChange={event => {
              setQuery(event.target.value)
              setVisible(6)
            }}
          />
        </div>
      </div>

      <div className="explorer-meta">
        <span>
          {loaded ? `${count} matching loaded records` : 'Awaiting data'}
        </span>

        {tab === 'objects' && (
          <select
            aria-label="Filter object type"
            value={kind}
            onChange={event => {
              setKind(event.target.value)
              setVisible(6)
            }}
          >
            <option value="all">All types</option>
            {kinds.map(value => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        )}
      </div>

      <div className="explorer-grid">

        {tab === 'objects' && filteredObjects
          .slice(0, visible)
          .map(object => (
            <Card
              key={object.id}
              as="article"
              className="artifact-card"
            >
              <CardHeader
                icon={<FileText size={22} />}
                title={object.name}
                description={object.kind}
                action={
                  <Badge tone="purple">
                    v{object.version}
                  </Badge>
                }
              />

              <CardContent>
                <AgentLink
                  id={object.agent_id}
                  name={object.agent_name}
                />

                <div className="artifact-date">
                  {formatDate(object.created_at)}
                </div>

                {expanded === object.id && (
                  <div className="artifact-details">
                    <span>Object ID</span>
                    <code>{object.id}</code>

                    <span>Marked as creation</span>
                    <strong>{object.creation ? 'Yes' : 'No'}</strong>

                    <span>License</span>
                    <strong>{object.license ?? 'Not specified'}</strong>

                    <span>Namespace</span>
                    <code>{object.namespace_id ?? 'None'}</code>
                  </div>
                )}
              </CardContent>

              <CardFooter>
                <button
                  className="research-button"
                  onClick={() => setViewing(object)}
                >
                  <FileText size={14} /> Open artifact
                </button>

                <button
                  className="artifact-expand"
                  aria-expanded={expanded === object.id}
                  onClick={() => setExpanded(
                    expanded === object.id ? null : object.id
                  )}
                >
                  {expanded === object.id ? 'Hide metadata' : 'Inspect metadata'}
                  <ChevronDown size={14} />
                </button>
              </CardFooter>
            </Card>
          ))}

        {tab === 'interactions' && filteredInteractions
          .slice(0, visible)
          .map(item => (
            <Card
              key={item.id}
              as="article"
              className="artifact-card"
            >
              <CardHeader
                icon={<MessageSquare size={22} />}
                title="Public interaction"
                description={formatDate(item.created_at)}
                action={<Badge tone="info">{item.kind}</Badge>}
              />

              <CardContent>
                <div className="interaction-agents">
                  <AgentLink id={item.actor} name={item.actor_name} />
                  <ArrowRight size={16} />
                  <AgentLink id={item.target} name={item.target_name} />
                </div>

                <p className="interaction-detail">
                  {item.detail}
                </p>
              </CardContent>

              <CardFooter>
                <span className="artifact-public">
                  Publicly recorded interaction
                </span>
              </CardFooter>
            </Card>
          ))}

        {tab === 'namespaces' && filteredNamespaces
          .slice(0, visible)
          .map(item => (
            <Card
              key={item.id}
              as="article"
              className="artifact-card"
            >
              <CardHeader
                icon={<Folder size={22} />}
                title={item.name}
                description="Public namespace"
                action={<Badge tone="success">Namespace</Badge>}
              />

              <CardContent>
                <AgentLink id={item.agent_id} name={item.agent_name} />

                <div className="artifact-date">
                  {formatDate(item.created_at)}
                </div>
              </CardContent>

              <CardFooter>
                <code className="namespace-id">{item.id}</code>
              </CardFooter>
            </Card>
          ))}

      </div>

      {count === 0 && (
        <div className="explorer-empty">
          <Database size={32} strokeWidth={1} />

          <p>
            {!loaded
              ? 'Waiting for public archive data...'
              : 'No matching public records.'}
          </p>
        </div>
      )}

      <div className="explorer-footer">
        {visible < count && (
          <button
            className="explorer-more"
            onClick={() => setVisible(value => value + 6)}
          >
            Show more <ChevronDown size={16} />
          </button>
        )}

        <a href={`${BASE}/explore#explorer`}>
          Open full explorer <ArrowUpRight size={14} />
        </a>
      </div>

    </section>
  )
}


