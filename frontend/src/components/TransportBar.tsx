import { Play, Pause, Repeat2, Download, Gauge, SkipBack, Music2 } from 'lucide-react'
import { timecode } from '../api'
export function TransportBar({ ready, playing, looping, rate, transpose, detectedKey, position, duration, exporting, onPlay, onLoop, onRate, onTranspose, onSeek, onExport }: {
  ready: boolean; playing: boolean; looping: boolean; rate: number; transpose: number; detectedKey: string
  position: number; duration: number; exporting: boolean
  onPlay: () => void; onLoop: () => void; onRate: (n: number) => void; onTranspose: (st: number) => void
  onSeek: (n: number) => void; onExport: () => void
}) {
  const stLabel = transpose === 0 ? '0' : (transpose > 0 ? `+${transpose}` : `${transpose}`)
  return <div className="transport">
    <div className="transport-left">
      <button className="play-button" disabled={!ready} aria-label={playing ? 'Pause' : 'Play'} title="Space" onClick={onPlay}>{playing ? <Pause size={19} fill="currentColor"/> : <Play size={19} fill="currentColor"/>}</button>
      <button className="icon-button" disabled={!ready} title="Return to start" aria-label="Return to start" onClick={() => onSeek(0)}><SkipBack size={18}/></button>
      <button className={'icon-button ' + (looping ? 'enabled' : '')} disabled={!ready} title="Loop region (L)" aria-label="Loop region" aria-pressed={looping} onClick={onLoop}><Repeat2 size={18}/></button>
      <div className="transport-divider"/>
      <div className="clock"><strong>{timecode(position)}</strong><span> / {timecode(duration)}</span></div>
    </div>
    <div className="transport-right">
      <div className={'transpose-pill ' + (transpose !== 0 ? 'shifted' : '')} title="Live Whole-Song Key Transpose (Tempo-Preserved, Drums Stay Natural)">
        <Music2 size={14}/>
        <button disabled={!ready || transpose <= -6} onClick={() => onTranspose(transpose - 1)} aria-label="Transpose down 1 semitone">−</button>
        <button className="transpose-val" disabled={!ready} onClick={() => onTranspose(0)} title="Click to reset key to original (0)">
          {detectedKey} <em>({stLabel})</em>
        </button>
        <button disabled={!ready || transpose >= 6} onClick={() => onTranspose(transpose + 1)} aria-label="Transpose up 1 semitone">+</button>
      </div>
      <label className="speed"><Gauge size={16}/><select aria-label="Playback speed" value={rate} disabled={!ready} onChange={e => onRate(+e.target.value)}>
        {[0.5, 0.6, 0.75, 0.85, 1, 1.1, 1.25].map(n => <option key={n} value={n}>{n === 1 ? '1.0' : String(n)}×</option>)}
      </select></label>
      <button className="button primary" disabled={!ready || exporting} onClick={onExport}><Download size={16}/>{exporting ? 'Exporting…' : 'Trim & Export Mix'}</button>
    </div>
  </div>
}
