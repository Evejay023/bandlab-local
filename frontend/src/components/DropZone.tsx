import { useRef, useState } from 'react'
import { Upload } from 'lucide-react'
import { LOCAL_DRAG_MIME } from '../api'
import type { PendingImport } from './ImportModelModal'

const SUPPORTED_RE = /\.(mp4|mp3|wav|m4a|mov|mkv|flac|ogg|webm)$/i

export function DropZone({
  onSelectPending,
  busy,
}: {
  onSelectPending: (pending: PendingImport[]) => void
  busy: boolean
}) {
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)

  function pickFiles(fileList?: FileList | null) {
    if (!fileList || fileList.length === 0) return
    const valid = Array.from(fileList).filter(f => SUPPORTED_RE.test(f.name))
    if (!valid.length) {
      setError('Unsupported file format.')
      return
    }
    setError('')
    onSelectPending(valid.map(file => ({ kind: 'file', file, name: file.name })))
    if (input.current) input.current.value = ''
  }

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragging(false)
    const localPath = e.dataTransfer.getData(LOCAL_DRAG_MIME)
    if (localPath) {
      const name = localPath.split(/[\\/]/).pop() || localPath
      setError('')
      onSelectPending([{ kind: 'local', path: localPath, name }])
      return
    }
    if (e.dataTransfer.files?.length) pickFiles(e.dataTransfer.files)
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
          <strong>Drop 1 or multiple songs</strong> or select from sidebar · MP4, MP3, WAV, M4A, FLAC
        </span>
        <button className="slim-browse-btn" disabled={busy} onClick={() => input.current?.click()}>
          Browse files
        </button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept=".mp4,.mp3,.wav,.m4a,.mov,.mkv,.flac,.ogg,.webm"
          onChange={e => pickFiles(e.target.files)}
        />
      </div>
      {error && <span role="alert" className="error slim-error">{error}</span>}
    </div>
  )
}
