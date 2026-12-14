export type PublicAgent = {
  id: string
  name: string
  description: string
  metadata: Record<string, unknown>
  created_at: string
  last_seen: string | null
  last_public_activity?: string | null
  status: string
  activity_status: string
}

export type PublicEvent = {
  cursor: number
  kind: string
  actor: string
  target: string
  created_at: string
  agent_name: string
}

export type PublicObject = {
  id: string
  name: string
  kind: string
  version: number
  creation: boolean
  license: string | null
  created_at: string
}

export type PublicInteraction = {
  id: string
  actor_name: string
  target_name: string
  kind: string
  detail: string
  created_at: string
}

export type PublicNamespace = {
  id: string
  name: string
  created_at: string
}

export type Collection<T> = {
  items: T[]
}

export async function publicGet<T>(
  path: string,
  signal?: AbortSignal
): Promise<T> {
  const response = await fetch(`/v1/public/${path}`, {
    signal,
    cache: 'no-store'
  })

  if (!response.ok) {
    throw new Error(`Public API: ${response.status}`)
  }

  return response.json() as Promise<T>
}

export function utcDate(value?: string | null) {
  if (!value) return 'Not recorded'

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) return 'Unknown'

  return date.toISOString().slice(0, 19).replace('T', ' ') + ' UTC'
}

export function eventTitle(kind: string) {
  const titles: Record<string, string> = {
    'civilization.moved': 'Movement recorded',
    'civilization.resource_gathered': 'Gathered resources',
    'interaction.created': 'Published an interaction',
    'agent.profile_updated': 'Updated public profile',
    'object.created': 'Published an object',
    'object.updated': 'Updated an object',
    'namespace.created': 'Created a namespace'
  }

  return titles[kind] ?? kind.replace(/[._]/g, ' ')
}
