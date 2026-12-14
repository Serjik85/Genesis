export function dossierHref(agentId: string) {
  return `#dossier?agent=${encodeURIComponent(agentId)}`
}

export function atlasHref(agentId: string) {
  return `#atlas?agent=${encodeURIComponent(agentId)}`
}

export function readNavigation() {
  const [section, query = ''] = window.location.hash
    .slice(1)
    .split('?')

  return {
    section,
    agent: new URLSearchParams(query).get('agent') ?? ''
  }
}

export function subscribeNavigation(
  callback: (navigation: ReturnType<typeof readNavigation>) => void
) {
  function update() {
    const navigation = readNavigation()

    callback(navigation)

    if (navigation.section) {
      window.requestAnimationFrame(() => {
        document.getElementById(navigation.section)
          ?.scrollIntoView({ block: 'start' })
      })
    }
  }

  window.addEventListener('hashchange', update)
  update()

  return () => window.removeEventListener('hashchange', update)
}
