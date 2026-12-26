import { useEffect, useRef, useState } from 'react'
import { AudioLines, Drum } from 'lucide-react'
import { DRUM_LANES, getInstrumentById } from '../audio/InstrumentCatalog'
import type { WorkshopTrack } from '../audio/types'
import { previewDrum, previewNote } from './Sequencer'

const keyMap: Record<string, number> = { a: 0, w: 1, s: 2, e: 3, d: 4, f: 5, t: 6, g: 7, y: 8, h: 9, u: 10, j: 11, k: 12 }
const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
const labels = Object.fromEntries(Object.entries(keyMap).map(([k, v]) => [v, k.toUpperCase()]))
export function LiveKeys({ track, drumTrack }: { track?: WorkshopTrack; drumTrack?: WorkshopTrack }) {
  const [mode, setMode] = useState<'keys' | 'pads'>('keys')
  const [active, setActive] = useState<number | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const octave = Math.max(1, Math.min(7, getInstrumentById(track?.instrumentId ?? '').defaultOctave - 1))
  const noteAt = (n: number) => names[n % 12] + (octave + Math.floor(n / 12))
  const hit = (n: number) => {
    if (!track || getInstrumentById(track.instrumentId).kind === 'drum') return
    setActive(n); window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setActive(null), 180)
    void previewNote(track, noteAt(n))
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (mode !== 'keys' || e.repeat || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement).closest('input, select, textarea, [contenteditable], [role="dialog"]')) return
      const n = keyMap[e.key.toLowerCase()]
      if (n !== undefined && track && getInstrumentById(track.instrumentId).kind !== 'drum') { e.preventDefault(); hit(n) }
    }
    window.addEventListener('keydown', onKey)
    return () => { window.removeEventListener('keydown', onKey); window.clearTimeout(timer.current) }
  })
  const whites = Array.from({ length: 24 }, (_, i) => i).filter(n => !names[n % 12].includes('#'))
  return <section className="panel live-panel">
    <div className="panel-heading"><div className="heading-icon"><AudioLines size={19}/></div><div><div className="kicker">LIVE INPUT</div><h2>Performance pads</h2></div>
      <div className="tab-switch"><button className={mode === 'keys' ? 'active' : ''} onClick={() => setMode('keys')}>Keyboard</button><button className={mode === 'pads' ? 'active' : ''} onClick={() => setMode('pads')}><Drum size={14}/> Drum pads</button></div>
    </div>
    {mode === 'keys' ? <>
      <div className="live-caption">{track && getInstrumentById(track.instrumentId).kind !== 'drum' ? track.name + ' · A–K to play' : 'Select a melodic track to play keys'}</div>
      <div className="keyboard">
        <div className="white-keys">{whites.map(n => <button key={n} className={active === n ? 'key-active' : ''} onPointerDown={() => hit(n)} aria-label={noteAt(n)}><small>{noteAt(n)}</small><b>{labels[n] ?? ''}</b></button>)}</div>
        {Array.from({ length: 24 }, (_, i) => i).filter(n => names[n % 12].includes('#')).map(n => {
          const before = whites.filter(w => w < n).length
          return <button key={n} className={'raised-key ' + (active === n ? 'key-active' : '')} style={{ left: (before / 14 * 100) + '%' }} onPointerDown={() => hit(n)} aria-label={noteAt(n)}><b>{labels[n] ?? ''}</b></button>
        })}
      </div>
    </> : <div className="pad-grid">{DRUM_LANES.map(l => <button key={l.id} disabled={!drumTrack} style={{ '--pad': l.color } as React.CSSProperties} onPointerDown={() => drumTrack && void previewDrum(drumTrack, l.id)}><Drum size={17}/>{l.label}</button>)}{!drumTrack && <p>Add a drum track to play pads.</p>}</div>}
  </section>
}
