import { useState } from 'react'
import { FolderPlus, Palette, Trash2, X } from 'lucide-react'
import {
  UI_THEMES,
  type DensityMode,
  type LibraryFolder,
  type MixerLayoutMode,
  type UiPrefs,
  type UiThemeId,
} from '../api'

export function CustomizePanel({
  prefs,
  onChangePrefs,
  folders,
  onAddFolder,
  onRemoveFolder,
  onClose,
}: {
  prefs: UiPrefs
  onChangePrefs: (next: UiPrefs) => void
  folders: LibraryFolder[]
  onAddFolder: (path: string, name?: string) => Promise<void>
  onRemoveFolder: (id: string) => Promise<void>
  onClose: () => void
}) {
  const [folderPath, setFolderPath] = useState('')
  const [folderName, setFolderName] = useState('')
  const [adding, setAdding] = useState(false)
  const [err, setErr] = useState('')

  async function submitFolder(e: React.FormEvent) {
    e.preventDefault()
    if (!folderPath.trim()) return
    setAdding(true)
    setErr('')
    try {
      await onAddFolder(folderPath.trim(), folderName.trim() || undefined)
      setFolderPath('')
      setFolderName('')
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Could not add folder')
    } finally {
      setAdding(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" role="dialog" aria-label="Customize UI" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-title">
            <Palette size={18} />
            <div>
              <strong>Customize Studio UI</strong>
              <small>Theme, mixer layout & auto-scan folders</small>
            </div>
          </div>
          <button className="icon-close" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>

        <div className="modal-section">
          <label className="modal-label">Accent theme</label>
          <div className="theme-grid">
            {(Object.keys(UI_THEMES) as UiThemeId[]).map(id => {
              const t = UI_THEMES[id]
              return (
                <button
                  key={id}
                  className={'theme-pill ' + (prefs.theme === id ? 'active' : '')}
                  onClick={() => onChangePrefs({ ...prefs, theme: id })}
                >
                  <i style={{ background: t.accent }} />
                  {t.label}
                </button>
              )
            })}
          </div>
        </div>

        <div className="modal-section">
          <label className="modal-label">Mixer position</label>
          <div className="segmented">
            {([
              ['auto', 'Auto (Right when sidebar hidden)'],
              ['right', 'Always Right'],
              ['bottom', 'Always Bottom'],
            ] as [MixerLayoutMode, string][]).map(([val, label]) => (
              <button
                key={val}
                className={prefs.mixerLayout === val ? 'active' : ''}
                onClick={() => onChangePrefs({ ...prefs, mixerLayout: val })}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="modal-section">
          <label className="modal-label">Interface density</label>
          <div className="segmented">
            {([
              ['comfortable', 'Comfortable'],
              ['compact', 'Compact Studio'],
            ] as [DensityMode, string][]).map(([val, label]) => (
              <button
                key={val}
                className={prefs.density === val ? 'active' : ''}
                onClick={() => onChangePrefs({ ...prefs, density: val })}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="modal-section">
          <label className="modal-label">Auto-scan music folders</label>
          <div className="folder-list">
            {folders.map(f => (
              <div className="folder-row" key={f.id}>
                <div>
                  <strong>{f.name}</strong>
                  <small>{f.path} · {f.exists ? `${f.files.length} tracks` : 'Folder not found'}</small>
                </div>
                <button
                  className="folder-del"
                  title="Remove folder"
                  onClick={() => void onRemoveFolder(f.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
          <form className="folder-form" onSubmit={e => void submitFolder(e)}>
            <input
              type="text"
              placeholder="Folder path (e.g. C:\Users\eveja\Desktop\Music)"
              value={folderPath}
              onChange={e => setFolderPath(e.target.value)}
            />
            <input
              type="text"
              placeholder="Label (optional)"
              value={folderName}
              onChange={e => setFolderName(e.target.value)}
              className="folder-name-input"
            />
            <button type="submit" className="button primary compact-btn" disabled={adding}>
              <FolderPlus size={14} /> Add
            </button>
          </form>
          {err && <p className="error compact-error">{err}</p>}
        </div>
      </div>
    </div>
  )
}
