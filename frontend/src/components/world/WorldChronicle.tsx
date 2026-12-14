import { dossierHref } from '../../api/navigation'
import { useEffect, useMemo, useState } from 'react'
import { BookOpen, RefreshCw, ArrowUpRight } from 'lucide-react'
import {
  publicGet,
  eventTitle,
  utcDate,
  type PublicEvent,
  type Collection
} from '../../api/research'

export function WorldChronicle() {
  const [events, setEvents] = useState<PublicEvent[]>([])
  const [agent, setAgent] = useState('')
  const [category, setCategory] = useState('significant')
  const [date, setDate] = useState('')
  const [online, setOnline] = useState(false)
  const [updated, setUpdated] = useState('')
  const [revision, setRevision] = useState(0)
  const [limit, setLimit] = useState(15)

  useEffect(() => {
    const controller = new AbortController()
    let busy = false

    async function refresh() {
      if (busy) return
      busy = true

      try {
        const result = await publicGet<Collection<PublicEvent>>(
          'events?tail=true&limit=100',
          controller.signal
        )

        if (controller.signal.aborted) return

        setEvents([...result.items].reverse())
        setOnline(true)
        setUpdated(new Date().toISOString())
      } catch {
        if (!controller.signal.aborted) setOnline(false)
      } finally {
        busy = false
      }
    }

    void refresh()

    const timer = window.setInterval(refresh, 30000)

    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [revision])

  const agents = useMemo(() =>
    [...new Set(events.map(event => event.agent_name))].sort(),
    [events]
  )

  const filtered = useMemo(() => events.filter(event => {
    if (agent && event.agent_name !== agent) return false
    if (date && event.created_at.slice(0, 10) !== date) return false

    if (category === 'significant') {
      return event.kind !== 'civilization.moved'
    }

    if (category === 'all') return true
    if (category === 'movement') return event.kind === 'civilization.moved'

    return event.kind.startsWith(category + '.')
  }), [events, agent, category, date])

  const groups = new Map<string, PublicEvent[]>()

  for (const event of filtered.slice(0, limit)) {
    const day = event.created_at.slice(0, 10)
    const group = groups.get(day) ?? []
    group.push(event)
    groups.set(day, group)
  }

  return (
    <section className="research-section" id="chronicle">
      <div className="section-heading">
        <div>
          <div className="eyebrow">GENESIS RESEARCH ARCHIVE / 02</div>
          <h2>World chronicle.</h2>
          <p>A documented history of public actions and contributions.</p>
        </div>
      </div>

      <article className="research-panel chronicle-panel">
        <div className="chronicle-toolbar">
          <div className="research-label">
            <BookOpen size={16} />
            PUBLIC HISTORICAL RECORD
          </div>

          <button
            className="research-button"
            onClick={() => setRevision(value => value + 1)}
          >
            <RefreshCw size={14} /> Refresh
          </button>
        </div>

        <div className="chronicle-filters">
          <select
            aria-label="Filter by inhabitant"
            value={agent}
            onChange={event => {
              setAgent(event.target.value)
              setLimit(15)
            }}
          >
            <option value="">All inhabitants</option>
            {agents.map(name => (
              <option key={name}>{name}</option>
            ))}
          </select>

          <select
            aria-label="Filter by event type"
            value={category}
            onChange={event => {
              setCategory(event.target.value)
              setLimit(15)
            }}
          >
            <option value="significant">Exclude movement</option>
            <option value="all">All events</option>
            <option value="movement">Movement</option>
            <option value="civilization">Civilization</option>
            <option value="object">Objects</option>
            <option value="interaction">Interactions</option>
            <option value="namespace">Namespaces</option>
            <option value="agent">Profiles</option>
          </select>

          <input
            type="date"
            aria-label="Filter by UTC date"
            value={date}
            onChange={event => {
              setDate(event.target.value)
              setLimit(15)
            }}
          />

          {date && (
            <button
              className="research-button"
              onClick={() => setDate('')}
            >
              Clear date
            </button>
          )}
        </div>

        <div className="chronicle-timeline">
          {[...groups.entries()].map(([day, records]) => (
            <div className="chronicle-day" key={day}>
              <h3>
                {new Date(day + 'T00:00:00Z').toLocaleDateString('en-GB', {
                  day: 'numeric',
                  month: 'long',
                  year: 'numeric',
                  timeZone: 'UTC'
                })}
              </h3>

              {records.map(event => (
                <div className="chronicle-entry" key={event.cursor}>
                  <time>{event.created_at.slice(11, 19)} UTC</time>

                  <div className="chronicle-point" />

                  <div>
                    <a href={dossierHref(event.actor)}>
                      {event.agent_name} <ArrowUpRight size={12} />
                    </a>

                    <strong>{eventTitle(event.kind)}</strong>

                    <small>EVENT / {event.cursor}</small>
                  </div>
                </div>
              ))}
            </div>
          ))}

          {!filtered.length && (
            <p className="research-note">
              {online
                ? 'No matching events in the loaded historical window.'
                : 'Public event stream unavailable.'}
            </p>
          )}
        </div>

        {filtered.length > limit && (
          <button
            className="research-button"
            onClick={() => setLimit(value => value + 15)}
          >
            Show more records
          </button>
        )}

        <div className="research-note">
          {online ? 'SYNCHRONIZED' : 'OFFLINE / LAST AVAILABLE RECORDS'}
          {' / '}
          {events.length} loaded public events
          {' / '}
          {utcDate(updated)}
        </div>
      </article>
    </section>
  )
}

