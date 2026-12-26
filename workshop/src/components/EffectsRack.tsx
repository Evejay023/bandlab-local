import { useState } from 'react'
import { SlidersHorizontal } from 'lucide-react'
import type { MasterFX, TrackFX, WorkshopTrack } from '../audio/types'
import { DEFAULT_TRACK_FX, DEFAULT_MASTER_FX } from '../store/presets'

const fxPresets: Record<string, Partial<TrackFX>> = {
  Clean: {},
  'Lo-Fi Warm': { filterFreq: 3200, filterQ: 1.2, distortion: 0.12, chorus: 0.2, reverbWet: 0.2, eqLow: 3, eqHigh: -5 },
  'Lush Hall': { chorus: 0.4, reverbWet: 0.55, reverbDecay: 5, delayWet: 0.1 },
  'Crunch Rock': { distortion: 0.55, eqMid: 4, compThreshold: -24, reverbWet: 0.12 },
  'Space Delay': { delayWet: 0.5, delayTime: '8n.', delayFeedback: 0.65, reverbWet: 0.35, reverbDecay: 3.5 },
}
type Knob = { key: keyof TrackFX; label: string; min: number; max: number; step: number; unit?: string }
const groups: { title: string; controls: Knob[] }[] = [
  { title: 'Equalizer', controls: [
    { key: 'eqLow', label: 'Low', min: -18, max: 12, step: 1, unit: 'dB' },
    { key: 'eqMid', label: 'Mid', min: -18, max: 12, step: 1, unit: 'dB' },
    { key: 'eqHigh', label: 'High', min: -18, max: 12, step: 1, unit: 'dB' }] },
  { title: 'Filter & drive', controls: [
    { key: 'filterFreq', label: 'Lowpass', min: 120, max: 18000, step: 10, unit: 'Hz' },
    { key: 'filterQ', label: 'Resonance', min: 0.5, max: 12, step: 0.1 },
    { key: 'distortion', label: 'Distortion', min: 0, max: 1, step: 0.01 },
    { key: 'chorus', label: 'Chorus', min: 0, max: 1, step: 0.01 }] },
  { title: 'Space & dynamics', controls: [
    { key: 'delayWet', label: 'Delay wet', min: 0, max: 1, step: 0.01 },
    { key: 'delayFeedback', label: 'Feedback', min: 0, max: 0.85, step: 0.01 },
    { key: 'reverbWet', label: 'Reverb wet', min: 0, max: 1, step: 0.01 },
    { key: 'reverbDecay', label: 'Decay', min: 0.4, max: 6, step: 0.1, unit: 's' },
    { key: 'compThreshold', label: 'Compressor', min: -48, max: 0, step: 1, unit: 'dB' }] },
]
function Slider({ label, value, min, max, step, unit, onChange }: {
  label: string; value: number; min: number; max: number; step: number; unit?: string; onChange: (v: number) => void
}) {
  return <label className="fx-slider"><span>{label}<b>{Number(value.toFixed(2))}{unit ? ' ' + unit : ''}</b></span>
    <input type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(+e.target.value)}/></label>
}
export function EffectsRack({ track, master, onTrack, onMaster }: {
  track?: WorkshopTrack; master: MasterFX; onTrack: (fx: TrackFX) => void; onMaster: (fx: MasterFX) => void
}) {
  const [tab, setTab] = useState<'track' | 'master'>('track')
  const [masterBypass, setMasterBypass] = useState(false)
  const [savedMaster, setSavedMaster] = useState<MasterFX | null>(null)
  function masterToggle() {
    if (masterBypass && savedMaster) { onMaster(savedMaster); setMasterBypass(false) }
    else { setSavedMaster(master); onMaster({ ...DEFAULT_MASTER_FX, volume: master.volume, compThreshold: 0, reverbWet: 0, limiterDb: -0.5 }); setMasterBypass(true) }
  }
  return <section className="panel fx-rack">
    <div className="panel-heading"><div className="heading-icon"><SlidersHorizontal size={19}/></div><div><div className="kicker">SIGNAL CHAIN</div><h2>Effects rack</h2></div>
      <div className="tab-switch"><button className={tab === 'track' ? 'active' : ''} onClick={() => setTab('track')}>Track FX</button><button className={tab === 'master' ? 'active' : ''} onClick={() => setTab('master')}>Master FX</button></div>
    </div>
    {tab === 'track' && track ? <>
      <div className="fx-toolbar"><span className="track-indicator" style={{ color: track.color }}><i style={{ background: track.color }}/>{track.name}</span>
        <button className={'bypass ' + (track.fx.bypass ? 'active' : '')} onClick={() => onTrack({ ...track.fx, bypass: !track.fx.bypass })}>{track.fx.bypass ? 'Bypassed' : 'Bypass'}</button></div>
      <div className="preset-group fx-presets">{Object.entries(fxPresets).map(([name, fx]) => <button key={name} onClick={() => onTrack({ ...DEFAULT_TRACK_FX, ...fx })}>{name}</button>)}</div>
      <div className={'fx-groups ' + (track.fx.bypass ? 'bypassed' : '')}>{groups.map(g => <div className="fx-group" key={g.title}><h3>{g.title}</h3>
        {g.controls.map(({ key, ...c }) => <Slider key={key} {...c} value={track.fx[key] as number} onChange={v => onTrack({ ...track.fx, [key]: v })}/>)}
        {g.title === 'Space & dynamics' && <label className="delay-select">Delay time <select value={track.fx.delayTime} onChange={e => onTrack({ ...track.fx, delayTime: e.target.value as TrackFX['delayTime'] })}>{['16n', '8n', '8n.', '4n'].map(v => <option key={v}>{v}</option>)}</select></label>}
      </div>)}</div>
    </> : tab === 'master' ? <>
      <div className="fx-toolbar"><span className="track-indicator">Master bus</span><button className={'bypass ' + (masterBypass ? 'active' : '')} onClick={masterToggle}>{masterBypass ? 'Bypassed' : 'Bypass'}</button></div>
      <div className={'fx-groups ' + (masterBypass ? 'bypassed' : '')}>
        <div className="fx-group"><h3>Master EQ</h3>{(['eqLow', 'eqMid', 'eqHigh'] as const).map((k, i) => <Slider key={k} label={['Low', 'Mid', 'High'][i]} value={master[k]} min={-12} max={12} step={1} unit="dB" onChange={v => onMaster({ ...master, [k]: v })}/>)}</div>
        <div className="fx-group"><h3>Master level</h3><Slider label="Volume" value={master.volume} min={0} max={1.5} step={0.01} onChange={v => onMaster({ ...master, volume: v })}/><Slider label="Limiter" value={master.limiterDb} min={-12} max={-0.5} step={0.5} unit="dB" onChange={v => onMaster({ ...master, limiterDb: v })}/></div>
        <div className="fx-group"><h3>Ambience & dynamics</h3><Slider label="Reverb wet" value={master.reverbWet} min={0} max={0.8} step={0.01} onChange={v => onMaster({ ...master, reverbWet: v })}/><Slider label="Compressor" value={master.compThreshold} min={-36} max={0} step={1} unit="dB" onChange={v => onMaster({ ...master, compThreshold: v })}/></div>
      </div>
    </> : <div className="empty">Select a track to edit its effects.</div>}
  </section>
}
