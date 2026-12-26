import { memo, useEffect, useMemo, useRef, useState } from 'react'
import { Grid2X2, Piano, Play } from 'lucide-react'
import { DRUM_LANES, getInstrumentById } from '../audio/InstrumentCatalog'
import { workshopEngine } from '../audio/WorkshopAudioEngine'
import type { DrumLaneId, DrumPattern, WorkshopTrack } from '../audio/types'
import { createEmptyDrumPattern } from '../store/presets'
import { prepareAudio } from './audioSession'

export async function previewDrum(track: WorkshopTrack, lane: DrumLaneId) {
  await prepareAudio()
  await workshopEngine.triggerDrum(track, lane)
}
export async function previewNote(track: WorkshopTrack, note: string) {
  await prepareAudio()
  await workshopEngine.triggerNote(track, note)
}
const beats: Record<string, Partial<Record<DrumLaneId, number[]>>> = {
  'Boom Bap': { kick: [0, 7, 10], snare: [4, 12], 'hihat-closed': [0, 2, 4, 6, 8, 10, 12, 14], rim: [3, 11] },
  'Trap 808': { kick: [0, 6, 10, 14], snare: [8], 'hihat-closed': [0, 2, 4, 5, 6, 8, 10, 11, 12, 14, 15], 'hihat-open': [12] },
  'Four on the Floor': { kick: [0, 4, 8, 12], clap: [4, 12], 'hihat-open': [2, 6, 10, 14] },
  Clear: {},
}

export const Sequencer = memo(function Sequencer({ track, bars, playing, onUpdate }: {
  track?: WorkshopTrack; bars: number; playing: boolean; onUpdate: (patch: Partial<WorkshopTrack>) => void
}) {
  const [length, setLength] = useState(4)
  const inst = track ? getInstrumentById(track.instrumentId) : null
  const [octave, setOctave] = useState(() => Math.max(1, Math.min(7, (inst?.defaultOctave ?? 4) - 1)))
  const gridRef = useRef<HTMLDivElement>(null)

  // Smoothly update default octave when switching tracks without destroying the DOM
  useEffect(() => {
    if (inst && inst.kind !== 'drum') {
      setOctave(Math.max(1, Math.min(7, inst.defaultOctave - 1)))
    }
  }, [inst?.id])

  const drum = inst?.kind === 'drum'
  const count = bars * 16

  // Zero-React-re-render playhead highlight: toggle CSS class directly on DOM cells!
  useEffect(() => {
    const root = gridRef.current
    if (!root) return
    let activeEls: Element[] = []
    const clear = () => {
      for (const el of activeEls) el.classList.remove('current-step')
      activeEls = []
    }
    if (!playing) {
      clear()
      return
    }
    return workshopEngine.subscribeStep(step => {
      clear()
      const idx = drum ? step % 16 : step
      const next = root.querySelectorAll(`[data-step="${idx}"]`)
      next.forEach(el => el.classList.add('current-step'))
      activeEls = Array.from(next)
    })
  }, [playing, drum, track?.id])

  const pitches = useMemo(() => {
    return Array.from({ length: 24 }, (_, i) => {
      const n = 23 - i
      return ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'][n % 12] + (octave + Math.floor(n / 12))
    })
  }, [octave])

  // O(1) lookup set instead of 1,536 array.find() calls per render!
  const activeNoteCells = useMemo(() => {
    const set = new Set<string>()
    if (!track || drum) return set
    for (const n of track.notes) {
      for (let s = n.step; s < n.step + n.durationSteps; s++) {
        set.add(`${n.note}:${s}`)
      }
    }
    return set
  }, [track?.notes, drum])

  function beatPreset(name: string) {
    const pattern = createEmptyDrumPattern()
    for (const lane of DRUM_LANES) for (const n of beats[name][lane.id] ?? []) pattern[lane.id][n] = true
    onUpdate({ drumPattern: pattern as DrumPattern })
  }
  function toggleNote(note: string, s: number) {
    if (!track) return
    const exists = track.notes.find(n => n.note === note && s >= n.step && s < n.step + n.durationSteps)
    if (exists) onUpdate({ notes: track.notes.filter(n => n.id !== exists.id) })
    else {
      void previewNote(track, note)
      onUpdate({ notes: [...track.notes, { id: crypto.randomUUID(), note, step: s, durationSteps: Math.min(length, count - s), velocity: 0.8 }] })
    }
  }
  return <section className="sequencer panel" ref={gridRef}>
    <div className="panel-heading"><div className="heading-icon">{drum ? <Grid2X2 size={19}/> : <Piano size={19}/>}</div>
      <div><div className="kicker">PATTERN EDITOR</div><h2>{drum ? 'Step sequencer' : 'Piano roll'}</h2></div>
      <span className="heading-badge">{drum ? '16 steps' : bars + ' bars'} · 1/16</span>
    </div>
    {!track ? <div className="empty">Add a track to start sequencing.</div> : <>
      <div className="editor-toolbar"><span className="track-indicator" style={{ color: track.color }}><i style={{ background: track.color }}/>{track.name}</span>
        {drum ? <div className="preset-group">{Object.keys(beats).map(p => <button key={p} onClick={() => beatPreset(p)}>{p}</button>)}</div>
          : <div className="preset-group"><label className="length-select">Octave <select value={octave} onChange={e => setOctave(+e.target.value)}>{[1, 2, 3, 4, 5, 6, 7].map(n => <option key={n} value={n}>C{n}</option>)}</select></label>
            <label className="length-select">Note length <select value={length} onChange={e => setLength(+e.target.value)}>{[1, 2, 4, 8, 16].map(n => <option key={n} value={n}>{n}/16</option>)}</select></label></div>}
      </div>
      {drum ? <div className="drum-scroll"><div className="drum-grid">
        <div className="grid-corner">VOICE</div>{Array.from({ length: 16 }, (_, i) => <div key={i} data-step={i} className="step-number">{String(i + 1).padStart(2, '0')}</div>)}
        {DRUM_LANES.map(lane => <DrumRow key={lane.id} lane={lane} track={track} onUpdate={onUpdate}/>)}
      </div></div> : <div className="piano-scroll"><div className="piano-grid" style={{ '--steps': count } as React.CSSProperties}>
        <div className="piano-key corner">NOTE</div>{Array.from({ length: count }, (_, s) => <div key={s} data-step={s} className="step-number">{s % 4 === 0 ? Math.floor(s / 16) + 1 + '.' + (Math.floor(s % 16 / 4) + 1) : '·'}</div>)}
        {pitches.map(note => <div className="piano-row" key={note}>
          <button className={'piano-key ' + (note.includes('#') ? 'black-key' : '')} onClick={() => void previewNote(track, note)}>{note}</button>
          {Array.from({ length: count }, (_, s) => {
            const hasNote = activeNoteCells.has(`${note}:${s}`)
            return <button key={s} data-step={s} aria-label={note + ' step ' + (s + 1)} onClick={() => toggleNote(note, s)} className={'note-cell ' + (note.includes('#') ? 'black-row ' : '') + (s % 16 === 0 ? 'bar-line ' : '') + (hasNote ? 'has-note' : '')} style={{ '--note': track.color } as React.CSSProperties}/>
          })}
        </div>)}
      </div></div>}
      <div className="editor-hint"><Play size={12}/> {drum ? 'Click steps to program · Click a voice to preview' : 'Click cells to add or remove notes · Click keys to preview'}</div>
    </>}
  </section>
})

const DrumRow = memo(function DrumRow({ lane, track, onUpdate }: {
  lane: typeof DRUM_LANES[number]; track: WorkshopTrack; onUpdate: (p: Partial<WorkshopTrack>) => void
}) {
  return <>
    <button className="drum-label" onClick={() => void previewDrum(track, lane.id)}><i style={{ background: lane.color }}/>{lane.label}</button>
    {Array.from({ length: 16 }, (_, i) => <button key={i} data-step={i} aria-label={lane.label + ' step ' + (i + 1)} aria-pressed={track.drumPattern[lane.id][i]}
      className={'step-cell ' + (Math.floor(i / 4) % 2 ? 'alternate ' : '') + (track.drumPattern[lane.id][i] ? 'hit' : '')}
      style={{ '--hit': lane.color } as React.CSSProperties}
      onClick={() => onUpdate({ drumPattern: { ...track.drumPattern, [lane.id]: track.drumPattern[lane.id].map((v, j) => j === i ? !v : v) } })}/>)}
  </>
})
