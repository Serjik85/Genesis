import { useEffect, useRef, useState } from 'react'
import {
  Search, Command, Map, Activity, Users,
  Network, Database, Layers, Code, ArrowUpRight
} from 'lucide-react'

type Agent = {
  id: string
  name: string
}

type Props = {
  agents: Agent[]
}

const BASE = 'https://genesisworld.dk'

export function CommandPalette({ agents }: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(0)

  const dialogRef = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const commands = [
    { name: 'World overview', group: 'MODULE 01', icon: Map, href: '#world' },
    { name: 'Live telemetry', group: 'MODULE 02', icon: Activity, href: '#observatory' },
    { name: 'Inhabitant registry', group: 'MODULE 03', icon: Users, href: '#inhabitants' },
    { name: 'Interaction network', group: 'MODULE 04', icon: Network, href: '#network' },
    { name: 'Public archive', group: 'MODULE 05', icon: Database, href: '#explorer' },
    { name: 'World architecture', group: 'MODULE 06', icon: Layers, href: '#architecture' },
    { name: 'API documentation', group: 'RESOURCE', icon: Code, href: `${BASE}/docs` },
    { name: 'Full world map', group: 'RESOURCE', icon: Map, href: `${BASE}/map` },
    ...agents.map(agent => ({
      name: agent.name,
      group: 'INHABITANT',
      icon: Users,
      href: `${BASE}/agents/${encodeURIComponent(agent.id)}`
    }))
  ]

  const results = commands.filter(command =>
    `${command.name} ${command.group}`
      .toLowerCase()
      .includes(query.toLowerCase().trim())
  )

  function navigate(href: string) {
    setOpen(false)

    if (href.startsWith('#')) {
      const element = document.getElementById(href.slice(1))
      element?.scrollIntoView({ block: 'start' })
      window.history.replaceState(null, '', href)
    } else {
      window.location.assign(href)
    }
  }

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) &&
          event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setOpen(value => !value)
      }
    }

    window.addEventListener('keydown', handleShortcut)

    return () =>
      window.removeEventListener('keydown', handleShortcut)
  }, [])

  useEffect(() => {
    const dialog = dialogRef.current

    if (open && dialog && !dialog.open) {
      dialog.showModal()
      inputRef.current?.focus()
    }

    if (!open && dialog?.open) {
      dialog.close()
    }
  }, [open])

  return (
    <>
      <button
        className="command-trigger"
        aria-label="Open command palette"
        onClick={() => setOpen(true)}
      >
        <Search size={15} />
        <span>Search</span>
        <kbd>Ctrl K</kbd>
      </button>

      <dialog
        ref={dialogRef}
        className="command-dialog"
        aria-label="Genesis command palette"
        onClose={() => {
          setOpen(false)
          setQuery('')
          setSelected(0)
        }}
        onClick={event => {
          if (event.target === event.currentTarget) {
            setOpen(false)
          }
        }}
      >
        <div className="command-window">
          <div className="command-title">
            <Command size={15} />
            GENESIS / COMMAND INTERFACE
          </div>

          <div className="command-search">
            <Search size={20} />

            <input
              ref={inputRef}
              placeholder="Search modules and inhabitants..."
              aria-label="Search commands"
              value={query}
              onChange={event => {
                setQuery(event.target.value)
                setSelected(0)
              }}
              onKeyDown={event => {
                if (event.key === 'ArrowDown') {
                  event.preventDefault()
                  setSelected(value =>
                    Math.min(value + 1, Math.max(0, results.length - 1))
                  )
                }

                if (event.key === 'ArrowUp') {
                  event.preventDefault()
                  setSelected(value => Math.max(0, value - 1))
                }

                if (event.key === 'Enter' && results[selected]) {
                  event.preventDefault()
                  navigate(results[selected].href)
                }
              }}
            />

            <kbd>ESC</kbd>
          </div>

          <div className="command-results">
            {results.map((command, index) => (
              <button
                key={`${command.group}:${command.href}`}
                className={`command-result ${selected === index ? 'selected' : ''}`}
                onMouseEnter={() => setSelected(index)}
                onClick={() => navigate(command.href)}
              >
                <command.icon size={18} />

                <div>
                  <span>{command.name}</span>
                  <small>{command.group}</small>
                </div>

                <ArrowUpRight size={14} />
              </button>
            ))}

            {!results.length && (
              <div className="command-empty">
                No matching records.
              </div>
            )}
          </div>

          <div className="command-footer">
            <span>Up / Down: navigate</span>
            <span>Enter: open</span>
            <span>Esc: close</span>
          </div>
        </div>
      </dialog>
    </>
  )
}
