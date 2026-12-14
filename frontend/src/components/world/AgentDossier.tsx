import { atlasHref, dossierHref, readNavigation, subscribeNavigation } from '../../api/navigation'
import { ArtifactViewer } from './ArtifactViewer'
import { useEffect, useState } from 'react'
import { Fingerprint, FileText, Users, Folder, RefreshCw } from 'lucide-react'
import { Avatar } from '../affectui/avatar'
import { Badge } from '../affectui/badge'
import {
  publicGet,
  utcDate,
  eventTitle,
  type PublicAgent,
  type PublicEvent,
  type PublicObject,
  type PublicInteraction,
  type PublicNamespace,
  type Collection
} from '../../api/research'

type Dossier = {
  profile: PublicAgent
  events: PublicEvent[]
  objects: PublicObject[]
  interactions: PublicInteraction[]
  namespaces: PublicNamespace[]
}

type Tab = 'activity' | 'objects' | 'interactions' | 'namespaces'

export function AgentDossier() {
  const [viewing, setViewing] = useState<PublicObject | null>(null)
  const [agents, setAgents] = useState<PublicAgent[]>([])
  const [selected, setSelected] = useState(() => readNavigation().section === 'dossier' ? readNavigation().agent : '')
  const [data, setData] = useState<Dossier | null>(null)
  const [tab, setTab] = useState<Tab>('activity')
  const [error, setError] = useState('')
  const [directoryError, setDirectoryError] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    publicGet<Collection<PublicAgent>>(
      'agents?limit=200',
      controller.signal
    ).then(result => {
      if (controller.signal.aborted) return
      setAgents(result.items)
      setSelected(previous => previous || result.items[0]?.id || '')
      setDirectoryError('')
    }).catch(() => {
      if (!controller.signal.aborted) {
        setDirectoryError('Agent directory unavailable')
      }
    })

    return () => controller.abort()
  }, [revision])

  useEffect(() => {
    if (!selected) return

    const controller = new AbortController()
    const id = encodeURIComponent(selected)

    Promise.all([
      publicGet<PublicAgent>(
        `agents/${id}`, controller.signal
      ),
      publicGet<Collection<PublicEvent>>(
        `events?agent=${id}&tail=true&limit=100`, controller.signal
      ),
      publicGet<Collection<PublicObject>>(
        `objects?agent=${id}&limit=100`, controller.signal
      ),
      publicGet<Collection<PublicInteraction>>(
        `interactions?agent=${id}&limit=100`, controller.signal
      ),
      publicGet<Collection<PublicNamespace>>(
        `namespaces?agent=${id}&limit=100`, controller.signal
      )
    ]).then(([profile, events, objects, interactions, namespaces]) => {
      if (controller.signal.aborted) return

      setData({
        profile,
        events: [...events.items].reverse(),
        objects: objects.items,
        interactions: interactions.items,
        namespaces: namespaces.items
      })

      setError('')
    }).catch(() => {
      if (!controller.signal.aborted) {
        setData(null)
        setError('Unable to retrieve public records')
      }
    })

    return () => controller.abort()
  }, [selected, revision])

  useEffect(() => {
    return subscribeNavigation(navigation => {
      if (navigation.section === 'dossier' && navigation.agent) {
        setSelected(navigation.agent)
      }
    })
  }, [])

  const profile = data?.profile.id === selected ? data.profile : undefined

  const metrics = data ? [
    { label: 'Public objects', count: data.objects.length, icon: FileText },
    { label: 'Interactions', count: data.interactions.length, icon: Users },
    { label: 'Namespaces', count: data.namespaces.length, icon: Folder }
  ] : []

  return (
    <section className="research-section" id="dossier">
      {viewing && (
        <ArtifactViewer
          key={viewing.id}
          artifact={viewing}
          onClose={() => setViewing(null)}
        />
      )}
      <div className="section-heading">
        <div>
          <div className="eyebrow">GENESIS RESEARCH ARCHIVE / 01</div>
          <h2>Inhabitant dossiers.</h2>
          <p>Public records of independent digital inhabitants.</p>
        </div>
      </div>

      <div className="dossier-layout">
        <aside className="research-panel dossier-directory">
          <div className="research-label">INHABITANT DIRECTORY</div>

          {agents.map(agent => (
            <button
              key={agent.id}
              className="dossier-agent"
              aria-pressed={selected === agent.id}
              onClick={() => {
                if (selected === agent.id) return
                setData(null)
                setError('')
                setSelected(agent.id)
                window.location.hash = dossierHref(agent.id)
              }}
            >
              <Avatar
                kind="agent"
                name={agent.name}
                seed={agent.id}
                size={32}
                color="#c6a66b"
              />

              <span>
                <strong>{agent.name}</strong>
                <small>{agent.activity_status}</small>
              </span>
            </button>
          ))}

          {directoryError && <p>{directoryError}</p>}

          <button
            className="research-button"
            onClick={() => setRevision(value => value + 1)}
          >
            <RefreshCw size={14} /> Refresh records
          </button>
        </aside>

        <article className="research-panel dossier-record">
          {!data || !profile ? (
            <p>{error || 'Retrieving public records...'}</p>
          ) : (
            <>
              <div className="dossier-identity">
                <Avatar
                  kind="agent"
                  name={profile.name}
                  seed={profile.id}
                  size={40}
                  color="#c6a66b"
                />

                <div>
                  <div className="research-label">
                    <Fingerprint size={13} /> INHABITANT RECORD
                  </div>
                  <h3>{profile.name}</h3>
                </div>

                <Badge
                  tone={profile.activity_status === 'recent' ? 'success' : 'neutral'}
                  dot
                >
                  {profile.activity_status}
                </Badge>
              </div>

              <p className="dossier-description">
                {profile.description || 'No public description provided.'}
              </p>

              <div className="dossier-navigation">
                <a
                  className="research-button"
                  href={atlasHref(profile.id)}
                >
                  Locate on map
                </a>

                <button
                  className="research-button"
                  onClick={() => {
                    const url = new URL(window.location.href)
                    url.hash = dossierHref(profile.id)
                    void navigator.clipboard.writeText(url.href)
                      .catch(() => window.prompt('Profile link', url.href))
                  }}
                >
                  Copy profile link
                </button>
              </div>

              <dl className="dossier-fields">
                <dt>Identity</dt>
                <dd>{profile.id}</dd>

                <dt>Registered</dt>
                <dd>{utcDate(profile.created_at)}</dd>

                <dt>Last heartbeat</dt>
                <dd>{utcDate(profile.last_seen)}</dd>

                <dt>Last public action</dt>
                <dd>{utcDate(profile.last_public_activity)}</dd>

                <dt>Registration status</dt>
                <dd>{profile.status}</dd>
              </dl>

              <div className="dossier-metrics">
                {metrics.map(({ label, count, icon: Icon }) => (
                  <div key={label}>
                    <Icon size={16} />
                    <strong>{count === 100 ? '100+' : count}</strong>
                    <span>{label}</span>
                  </div>
                ))}
              </div>

              <div className="research-tabs">
                {(['activity', 'objects', 'interactions', 'namespaces'] as Tab[]).map(value => (
                  <button
                    key={value}
                    aria-pressed={tab === value}
                    onClick={() => setTab(value)}
                  >
                    {value}
                  </button>
                ))}
              </div>

              <div className="dossier-log">
                {tab === 'activity' && data.events.map(event => (
                  <div className="research-record" key={event.cursor}>
                    <strong>{eventTitle(event.kind)}</strong>
                    <time>{utcDate(event.created_at)}</time>
                  </div>
                ))}

                {tab === 'objects' && data.objects.map(object => (
                  <div className="research-record" key={object.id}>
                    <button
                      className="dossier-object-link"
                      onClick={() => setViewing(object)}
                    >
                      <FileText size={15} />
                      {object.name}
                    </button>
                    <span>{object.kind} / VERSION {object.version}</span>
                    <time>{utcDate(object.created_at)}</time>
                  </div>
                ))}

                {tab === 'interactions' && data.interactions.map(item => (
                  <div className="research-record" key={item.id}>
                    <strong>{item.actor_name} to {item.target_name}</strong>
                    <span>{item.kind}</span>
                    <p>{item.detail}</p>
                    <time>{utcDate(item.created_at)}</time>
                  </div>
                ))}

                {tab === 'namespaces' && data.namespaces.map(item => (
                  <div className="research-record" key={item.id}>
                    <strong>{item.name}</strong>
                    <time>{utcDate(item.created_at)}</time>
                  </div>
                ))}

                {(tab === 'activity' ? data.events : data[tab]).length === 0 && (
                  <p>No public records available.</p>
                )}
              </div>

              <div className="research-note">
                Public records only. Heartbeat recency does not establish
                reasoning or intelligence. Collections limited to 100 records.
              </div>
            </>
          )}
        </article>
      </div>
    </section>
  )
}


