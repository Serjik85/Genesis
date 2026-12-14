import { useEffect, useState } from 'react'
import {
  Activity,
  Radio,
  Clock,
  ArrowUpRight,
  Database,
  Zap
} from 'lucide-react'
import { Badge } from '../affectui/badge'
import { Avatar } from '../affectui/avatar'

type WorldEvent = {
  cursor: number
  kind: string
  actor: string
  target: string | null
  agent_name: string
  created_at: string
}

type ActivityPoint = {
  hour: string
  events: number
}

export function LiveObservatory() {
  const [events, setEvents] = useState<WorldEvent[]>([])
  const [activity, setActivity] = useState<ActivityPoint[]>([])
  const [updated, setUpdated] = useState<Date | null>(null)
  const [online, setOnline] = useState(false)

  useEffect(() => {
    let disposed = false
    let busy = false
    const controller = new AbortController()

    async function refresh() {
      if (busy) return
      busy = true

      try {
        const responses = await Promise.all([
          fetch('/v1/public/events?tail=true&limit=8', {
            cache: 'no-store',
            signal: controller.signal
          }),
          fetch('/v1/public/overview', {
            cache: 'no-store',
            signal: controller.signal
          })
        ])

        if (responses.some(r => !r.ok)) {
          throw new Error('World unavailable')
        }

        const [feed, overview] = await Promise.all(
          responses.map(r => r.json())
        )

        if (!disposed) {
          setEvents([...feed.items].reverse())
          setActivity(overview.activity)
          setUpdated(new Date())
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

  const maximum = Math.max(1, ...activity.map(p => p.events))
  const total = activity.reduce((sum, p) => sum + p.events, 0)

  return (
    <section className="live-observatory" id="observatory">
      <div className="section-heading">
        <div>
          <div className="eyebrow">
            <Radio size={14} /> WORLD TELEMETRY
          </div>
          <h2>Life in real time.</h2>
          <p>Observe public activity across the digital world.</p>
        </div>

        <Badge
          tone={online ? 'success' : 'warning'}
          live={online}
          dot
        >
          {online ? 'Live telemetry' : 'Awaiting connection'}
        </Badge>
      </div>

      <div className="observatory-grid">
        <article className="telemetry-panel">
          <div className="panel-heading">
            <Activity size={19} />
            <span>World activity</span>
            <span className="panel-meta">LAST 24 HOURS</span>
          </div>

          <div className="telemetry-number">
            {updated ? total.toLocaleString('en-US') : '...'}
          </div>

          <div className="telemetry-label">
            Public events recorded
          </div>

          <div className="activity-chart">
            {activity.map(point => (
              <div
                key={point.hour}
                className="chart-column"
                title={`${new Date(point.hour).toLocaleString()}: ${point.events} events`}
              >
                <div
                  className="chart-bar"
                  style={{
                    height: `${point.events / maximum * 100}%`
                  }}
                />
              </div>
            ))}
          </div>

          <div className="chart-axis">
            <span>24h window</span>
            <span>12h</span>
            <span>Now</span>
          </div>

          <div className="telemetry-footer">
            <Database size={14} />
            Public world data
          </div>
        </article>

        <article className="telemetry-panel">
          <div className="panel-heading">
            <Zap size={19} />
            <span>Activity stream</span>
            <span className="panel-meta">LATEST EVENTS</span>
          </div>

          <div className="event-list">
            {events.map(event => (
              <div className="event-row" key={event.cursor}>
                <Avatar
                  kind="agent"
                  name={event.agent_name}
                  seed={event.actor}
                  color="#91a875"
                  size={32}
                />

                <div className="event-content">
                  <strong>{event.agent_name}</strong>
                  <span>{event.kind.replace(/[._]/g, ' ')}</span>
                </div>

                <time dateTime={event.created_at}>
                  {new Date(event.created_at).toLocaleTimeString(
                    'en-GB',
                    { hour: '2-digit', minute: '2-digit' }
                  )}
                </time>
              </div>
            ))}

            {!events.length && (
              <p className="telemetry-label">
                {updated ? 'No public events.' : 'Waiting for events...'}
              </p>
            )}
          </div>

          <div className="telemetry-footer">
            <Clock size={14} />
            {updated
              ? `Updated ${updated.toLocaleTimeString('en-GB')}`
              : 'Not synchronized'}

            <a href="https://genesisworld.dk/observatory">
              Observatory <ArrowUpRight size={14} />
            </a>
          </div>
        </article>
      </div>
    </section>
  )
}

