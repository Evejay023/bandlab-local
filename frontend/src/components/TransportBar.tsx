import { Play, Pause, Repeat2, Download, Gauge, SkipBack } from 'lucide-react'
import { timecode } from '../api'
export function TransportBar({ ready, playing, looping, rate, position, duration, exporting, onPlay, onLoop, onRate, onSeek, onExport }: {
  ready: boolean; playing: boolean; looping: boolean; rate: number; position: number; duration: number
  exporting: boolean; onPlay: () => void; onLoop: () => void; onRate: (n: number) => void
  onSeek: (n: number) => void; onExport: () => void
}) {
  return <div className="transport">
    <div className="transport-left">
      <button className="play-button" disabled={!ready} aria-label={playing ? 'Pause' : 'Play'} title="Space" onClick={onPlay}>{playing ? <Pause size={19} fill="currentColor"/> : <Play size={19} fill="currentColor"/>}</button>
      <button className="icon-button" disabled={!ready} title="Return to start" aria-label="Return to start" onClick={() => onSeek(0)}><SkipBack size={18}/></button>
      <button className={'icon-button ' + (looping ? 'enabled' : '')} disabled={!ready} title="Loop region (L)" aria-label="Loop region" aria-pressed={looping} onClick={onLoop}><Repeat2 size={18}/></button>
      <div className="transport-divider"/>
      <div className="clock"><strong>{timecode(position)}</strong><span> / {timecode(duration)}</span></div>
    </div>
    <div className="transport-right">
      <label className="speed"><Gauge size={16}/><select aria-label="Playback speed" value={rate} disabled={!ready} onChange={e => onRate(+e.target.value)}>
        {[0.5, 0.6, 0.75, 0.85, 1, 1.1, 1.25].map(n => <option key={n} value={n}>{n === 1 ? '1.0' : String(n)}×</option>)}
      </select></label>
      <button className="button primary" disabled={!ready || exporting} onClick={onExport}><Download size={16}/>{exporting ? 'Exporting…' : 'Trim & Export Mix'}</button>
    </div>
  </div>
}
