import { useRef, useState } from 'react'
import { Upload } from 'lucide-react'
import { LOCAL_DRAG_MIME } from '../api'
import type { PendingImport } from './ImportModelModal'

export function DropZone({
  onSelectPending,
  busy,
}: {
  onSelectPending: (pending: PendingImport) => void
  busy: boolean
}) {
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)

  function pickFile(file?: File) {
    if (!file || busy) return
    if (!/\.(mp4|mp3|wav|m4a|mov|mkv|flac|ogg|webm)$/i.test(file.name)) {
      setError('Unsupported file format.')
      return
    }
    setError('')
    onSelectPending({ kind: 'file', file, name: file.name })
    if (input.current) input.current.value = ''
  }

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragging(false)
    if (busy) return
    const localPath = e.dataTransfer.getData(LOCAL_DRAG_MIME)
    if (localPath) {
      const name = localPath.split(/[\\/]/).pop() || localPath
      setError('')
      onSelectPending({ kind: 'local', path: localPath, name })
      return
    }
    const file = e.dataTransfer.files?.[0]
    if (file) pickFile(file)
  }

  return (
    <div className="import-strip">
      <div
        className={'drop-slim ' + (dragging ? 'dragging' : '')}
        onDragOver={e => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <Upload size={14} className="drop-slim-icon" />
        <span className="drop-slim-text">
          <strong>Drop music here</strong> or click any song in the sidebar · MP4, MP3, WAV, M4A, FLAC
        </span>
        <button className="slim-browse-btn" disabled={busy} onClick={() => input.current?.click()}>
          Browse file
        </button>
        <input
          ref={input}
          type="file"
          hidden
          accept=".mp4,.mp3,.wav,.m4a,.mov,.mkv,.flac,.ogg,.webm"
          onChange={e => pickFile(e.target.files?.[0])}
        />
      </div>
      {error && <span role="alert" className="error slim-error">{error}</span>}
    </div>
  )
}
