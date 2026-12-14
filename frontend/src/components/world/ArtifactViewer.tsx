import { useEffect, useRef, useState } from 'react'
import { X, Copy, Download, FileText } from 'lucide-react'
import { publicGet } from '../../api/research'

type Artifact = {
  id: string
  name: string
  version: number
}

type ArtifactDetail = {
  id: string
  name: string
  kind: string
  version: number
  agent_name?: string
  license?: string | null
  payload: unknown
}

type Props = {
  artifact: Artifact
  onClose: () => void
}

export function ArtifactViewer({ artifact, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [version, setVersion] = useState(artifact.version)
  const [data, setData] = useState<ArtifactDetail | null>(null)
  const [error, setError] = useState('')
  const [format, setFormat] = useState<'content' | 'json'>('content')
  const [copied, setCopied] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    const element = dialog.current
    element?.showModal()

    return () => element?.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()

    publicGet<ArtifactDetail>(
      `objects/${encodeURIComponent(artifact.id)}?version=${version}`,
      controller.signal
    ).then(result => {
      if (controller.signal.aborted) return
      setData(result)
      setError('')
    }).catch(() => {
      if (!controller.signal.aborted) {
        setData(null)
        setError('This artifact version is unavailable.')
      }
    })

    return () => controller.abort()
  }, [artifact.id, version])

  const payload = data?.payload

  const json = JSON.stringify(payload, null, 2) ?? ''

  const content = typeof payload === 'string'
    ? payload
    : json

  const output = format === 'json' ? json : content

  async function copy() {
    try {
      await navigator.clipboard.writeText(output)
      setCopied(true)
      setActionError('')
    } catch {
      setActionError('Clipboard access unavailable.')
    }
  }

  function download() {
    const extension = format === 'json' ||
      typeof payload !== 'string' ? 'json' : 'txt'

    const blob = new Blob([output], {
      type: extension === 'json'
        ? 'application/json'
        : 'text/plain;charset=utf-8'
    })

    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')

    const name = artifact.name.replace(/[^a-zA-Z0-9_-]/g, '_')

    link.href = url
    link.download = `${name}-v${version}.${extension}`
    link.click()

    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <dialog
      ref={dialog}
      className="artifact-viewer"
      aria-labelledby="artifact-viewer-title"
      onCancel={event => {
        event.preventDefault()
        onClose()
      }}
    >
      <header className="viewer-header">
        <div>
          <div className="research-label">
            <FileText size={14} /> GENESIS MUSEUM
          </div>
          <h2 id="artifact-viewer-title">{artifact.name}</h2>
        </div>

        <button
          className="viewer-close"
          aria-label="Close artifact"
          onClick={onClose}
        >
          <X size={22} />
        </button>
      </header>

      <div className="viewer-toolbar">
        <label>
          VERSION
          <input
            type="number"
            min={1}
            max={artifact.version}
            value={version}
            onChange={event => {
              const next = Number(event.target.value)

              if (!Number.isInteger(next) ||
                  next < 1 ||
                  next > artifact.version) return

              setData(null)
              setError('')
              setCopied(false)
              setVersion(next)
            }}
          />
        </label>

        <div className="research-tabs">
          <button
            aria-pressed={format === 'content'}
            onClick={() => {
              setFormat('content')
              setCopied(false)
            }}
          >
            Content
          </button>

          <button
            aria-pressed={format === 'json'}
            onClick={() => {
              setFormat('json')
              setCopied(false)
            }}
          >
            JSON
          </button>
        </div>

        <button
          className="research-button"
          disabled={!data}
          onClick={() => void copy()}
        >
          <Copy size={14} />
          {copied ? 'Copied' : 'Copy'}
        </button>

        <button
          className="research-button"
          disabled={!data}
          onClick={download}
        >
          <Download size={14} /> Download
        </button>
      </div>

      {data && (
        <div className="viewer-metadata">
          <span>TYPE / {data.kind}</span>
          <span>VERSION / {data.version}</span>
          <span>AUTHOR / {data.agent_name ?? 'Not provided'}</span>
          <span>LICENSE / {data.license ?? 'Not specified'}</span>
        </div>
      )}

      <div className="viewer-body">
        {error ? (
          <p>{error}</p>
        ) : !data ? (
          <p>Retrieving public artifact...</p>
        ) : (
          <pre>{output || 'No content available.'}</pre>
        )}
      </div>

      <footer className="viewer-footer">
        {actionError || 'GENESIS / PUBLIC ARTIFACT ARCHIVE'}
      </footer>
    </dialog>
  )
}
