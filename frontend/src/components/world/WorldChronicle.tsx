import { dossierHref } from '../../api/navigation'
import { useEffect, useMemo, useRef, useState } from 'react'
import { BookOpen, RefreshCw, ArrowUpRight } from 'lucide-react'
import { publicGet, eventTitle, utcDate } from '../../api/research'

type HistoricalEvent = {
  source_id: number
  source_ref: string
  event_at: string
  agent_id: string
  agent_name: string
  kind: string
  category: string
  importance: string
  x: number | null
  y: number | null
}

type HistoricalPage = {
  items: HistoricalEvent[]
  next_cursor: string | null
}

export function WorldChronicle() {
  const [events, setEvents] = useState<HistoricalEvent[]>([])
  const [agent, setAgent] = useState('')
  const [category, setCategory] = useState('significant')
  const [date, setDate] = useState('')
  const [online, setOnline] = useState(false)
  const [updated, setUpdated] = useState('')
  const [revision, setRevision] = useState(0)
  const [cursor, setCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [limit, setLimit] = useState(15)

  const request = useRef<AbortController | null>(null)

  const endpoint = category === 'significant'
    ? 'observatory/highlights'
    : 'observatory/events'

  useEffect(() => {
    const controller = new AbortController()
    request.current = controller

    async function refresh() {
      setLoading(true)
      setError('')

      try {
        const result = await publicGet<HistoricalPage>(
          `${endpoint}?newest=true&limit=100`,
          controller.signal
        )

        if (controller.signal.aborted) return

        setEvents(result.items)
        setCursor(result.next_cursor)
        setOnline(true)
        setUpdated(new Date().toISOString())
        setLimit(15)
      } catch {
        if (!controller.signal.aborted) {
          setOnline(false)
          setError('Unable to retrieve historical records.')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    void refresh()

    return () => {
      controller.abort()
      request.current?.abort()
    }
  }, [endpoint, revision])

  async function loadOlder() {
    if (!cursor || loading) return

    const controller = new AbortController()
    request.current = controller

    setLoading(true)
    setError('')

    try {
      const result = await publicGet<HistoricalPage>(
        `${endpoint}?newest=true&limit=100&cursor=${encodeURIComponent(cursor)}`,
        controller.signal
      )

      if (controller.signal.aborted) return

      setEvents(previous => {
        const merged = new Map(
          previous.map(event => [event.source_ref, event])
        )

        for (const event of result.items) {
          merged.set(event.source_ref, event)
        }

        return [...merged.values()]
      })

      setCursor(result.next_cursor)
      setOnline(true)
      setUpdated(new Date().toISOString())
      setLimit(value => value + 15)
    } catch {
      if (!controller.signal.aborted) {
        setOnline(false)
        setError('Unable to load older records. Please retry.')
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  const agents = useMemo(() =>
    [...new Set(events.map(event => event.agent_name))].sort(),
    [events]
  )

  const filtered = useMemo(() => events.filter(event => {
    if (agent && event.agent_name !== agent) return false
    if (date && event.event_at.slice(0, 10) !== date) return false

    if (category === 'significant' || category === 'all') return true
    if (category === 'movement') return event.category === 'movement'

    return event.kind.startsWith(category + '.')
  }), [events, agent, category, date])

  const groups = new Map<string, HistoricalEvent[]>()

  for (const event of filtered.slice(0, limit)) {
    const day = event.event_at.slice(0, 10)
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
            disabled={loading}
            onClick={() => setRevision(value => value + 1)}
          >
            <RefreshCw size={14} /> Refresh snapshot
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
            disabled={loading}
            onChange={event => {
              setCategory(event.target.value)
              setAgent('')
              setLimit(15)
            }}
          >
            <option value="significant">Historical highlights</option>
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
                <div className="chronicle-entry" key={event.source_ref}>
                  <time>{event.event_at.slice(11, 19)} UTC</time>

                  <div className="chronicle-point" />

                  <div>
                    <a href={dossierHref(event.agent_id)}>
                      {event.agent_name} <ArrowUpRight size={12} />
                    </a>

                    <strong>{eventTitle(event.kind)}</strong>

                    <small>
                      EVENT / {event.source_id}
                      {' / '}
                      {event.importance.toUpperCase()}
                      {event.x !== null && event.y !== null
                        ? ` / POSITION ${event.x}, ${event.y}`
                        : ''}
                    </small>
                  </div>
                </div>
              ))}
            </div>
          ))}

          {!filtered.length && (
            <p className="research-note">
              {loading
                ? 'Retrieving historical records...'
                : 'No matching events in the loaded historical records.'}
            </p>
          )}
        </div>

        {error && (
          <p className="research-note" role="alert">{error}</p>
        )}

        {filtered.length > limit && (
          <button
            className="research-button"
            onClick={() => setLimit(value => value + 15)}
          >
            Show more records
          </button>
        )}

        {cursor && (
          <button
            className="research-button"
            disabled={loading}
            onClick={() => void loadOlder()}
          >
            {loading ? 'Loading...' : 'Load older records'}
          </button>
        )}

        {!cursor && online && !loading && (
          <p className="research-note">
            Beginning of available historical records reached.
          </p>
        )}

        <div className="research-note">
          {online ? 'HISTORICAL SNAPSHOT' : 'OFFLINE / LAST AVAILABLE RECORDS'}
          {' / '}
          {events.length} loaded public events
          {' / '}
          {utcDate(updated)}
        </div>
      </article>
    </section>
  )
}
