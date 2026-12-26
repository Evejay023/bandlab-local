import { useState } from 'react'
import { Plus, Trash2, ChevronDown, Search, X, Music2 } from 'lucide-react'
import { INSTRUMENT_CATEGORIES, INSTRUMENTS, getInstrumentById } from '../audio/InstrumentCatalog'
import type { InstrumentCategory, WorkshopTrack } from '../audio/types'

export function TrackSidebar({ tracks, selected, onSelect, onUpdate, onDelete, onBrowse }: {
  tracks: WorkshopTrack[]; selected: string; onSelect: (id: string) => void
  onUpdate: (id: string, patch: Partial<WorkshopTrack>) => void; onDelete: (id: string) => void
  onBrowse: (id?: string) => void
}) {
  return <aside className="track-sidebar">
    <div className="sidebar-title"><div><div className="kicker">SESSION</div><h2>Tracks <span className="count">{tracks.length}</span></h2></div></div>
    <div className="track-stack">{tracks.map((t, i) => {
      const inst = getInstrumentById(t.instrumentId)
      return <div key={t.id} className={'track-card ' + (selected === t.id ? 'selected-track' : '')} style={{ '--track': t.color } as React.CSSProperties}>
        <button className="track-select" onClick={() => onSelect(t.id)}><span className="track-number">{String(i + 1).padStart(2, '0')}</span><strong>{t.name}</strong></button>
        <button className="instrument-badge" onClick={() => onBrowse(t.id)}><Music2 size={12}/>{inst.category} <ChevronDown size={12}/></button>
        <div className="track-actions">
          <button className={t.muted ? 'lit' : ''} aria-label={'Mute ' + t.name} aria-pressed={t.muted} onClick={() => onUpdate(t.id, { muted: !t.muted })}>M</button>
          <button className={t.solo ? 'lit' : ''} aria-label={'Solo ' + t.name} aria-pressed={t.solo} onClick={() => onUpdate(t.id, { solo: !t.solo })}>S</button>
          <button className="delete" aria-label={'Delete ' + t.name} onClick={() => onDelete(t.id)}><Trash2 size={14}/></button>
        </div>
        <label className="mini-control">Vol <input aria-label={t.name + ' volume'} type="range" min="0" max="1.5" step=".01" value={t.volume} onChange={e => onUpdate(t.id, { volume: +e.target.value })}/><span>{Math.round(t.volume * 100)}%</span></label>
        <label className="mini-control">Pan <input aria-label={t.name + ' pan'} type="range" min="-1" max="1" step=".01" value={t.pan} onChange={e => onUpdate(t.id, { pan: +e.target.value })}/><span>{t.pan === 0 ? 'C' : Math.round(Math.abs(t.pan) * 100) + (t.pan < 0 ? 'L' : 'R')}</span></label>
      </div>
    })}</div>
    <button className="add-track" onClick={() => onBrowse()}><Plus size={17}/> Add Track</button>
  </aside>
}

export function InstrumentBrowser({ onClose, onPick, replacing }: { onClose: () => void; onPick: (id: string) => void; replacing: boolean }) {
  const [category, setCategory] = useState<InstrumentCategory | 'All'>('All')
  const [search, setSearch] = useState('')
  const items = INSTRUMENTS.filter(i => (category === 'All' || i.category === category) && (i.name + ' ' + i.category).toLowerCase().includes(search.toLowerCase()))
  return <div className="modal-backdrop" onMouseDown={onClose}><section role="dialog" aria-modal="true" aria-label="Instrument browser" className="browser-modal" onMouseDown={e => e.stopPropagation()}>
    <div className="modal-heading"><div><div className="kicker">INSTRUMENT LIBRARY</div><h2>{replacing ? 'Change instrument' : 'Add an instrument'}</h2></div><button className="square" onClick={onClose} aria-label="Close browser"><X size={18}/></button></div>
    <label className="search-box"><Search size={17}/><input autoFocus placeholder="Search instruments…" value={search} onChange={e => setSearch(e.target.value)}/></label>
    <div className="category-tabs">{(['All', ...INSTRUMENT_CATEGORIES] as const).map(c => <button key={c} className={category === c ? 'active' : ''} onClick={() => setCategory(c)}>{c}</button>)}</div>
    <div className="instrument-grid">{items.map(i => <button key={i.id} className="instrument-option" onClick={() => onPick(i.id)}><span style={{ background: i.color }}/><div><strong>{i.name}</strong><small>{i.category} · {i.kind}</small></div></button>)}</div>
    {!items.length && <p className="empty">No matching instruments.</p>}
  </section></div>
}
