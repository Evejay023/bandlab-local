import { useEffect, useRef } from 'react'
import { AudioWaveform, Drum } from 'lucide-react'
import { stemInfo, timecode } from '../api'
import { allNames } from './StemMixer'
import type { StemName } from '../audio/StemAudioEngine'

function previewPeaks(seed: number) {
  return Float32Array.from({ length: 1200 }, (_, i) => {
    const envelope = 0.35 + 0.23 * Math.sin(i * 0.031 + seed) + 0.16 * Math.sin(i * 0.079)
    const beat = 0.55 + 0.45 * Math.abs(Math.sin(i * (0.048 + seed * 0.003)))
    const noise = Math.abs(Math.sin(i * 12.9898 + seed * 78.233) * 43758.5453) % 1
    return Math.max(0.025, Math.min(0.9, envelope * beat * (0.5 + noise * 0.7)))
  })
}
const previews = new Map(allNames.map((n, i) => [n, previewPeaks(i + 1)]))
export function WaveformTimeline({ names, peaks, duration, position, start, end, looping, preview, onSeek, onRegion, onOpenDrumViz }: {
  names: StemName[]; peaks: Map<StemName, Float32Array>; duration: number; position: number
  start: number; end: number; looping: boolean; preview: boolean
  onSeek: (n: number) => void; onRegion: (a: number, b: number) => void; onOpenDrumViz: () => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const plot = useRef<HTMLDivElement>(null)
  const dragging = useRef<'start' | 'end' | 'seek' | null>(null)
  const length = duration || 120
  const pct = (v: number) => Math.max(0, Math.min(100, v / length * 100))
  const left = preview ? length * 0.19 : start
  const right = preview ? length * 0.76 : end
  useEffect(() => {
    const el = canvas.current, host = plot.current
    if (!el || !host) return
    const draw = () => {
      const w = host.clientWidth, h = host.clientHeight, dpr = window.devicePixelRatio || 1
      if (!w || !h) return
      el.width = Math.round(w * dpr); el.height = Math.round(h * dpr)
      const ctx = el.getContext('2d')
      if (!ctx) return
      ctx.scale(dpr, dpr)
      const row = h / names.length
      ctx.strokeStyle = '#252a32'; ctx.lineWidth = 1
      for (let i = 0; i <= 12; i++) {
        const x = Math.round(w * i / 12) + 0.5
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke()
      }
      names.forEach((name, r) => {
        const y = (r + 0.5) * row
        ctx.strokeStyle = '#272c34'
        ctx.beginPath(); ctx.moveTo(0, (r + 1) * row - 0.5); ctx.lineTo(w, (r + 1) * row - 0.5); ctx.stroke()
        const data = preview ? previews.get(name) : peaks.get(name)
        if (!data) return
        ctx.fillStyle = stemInfo[name].color
        ctx.globalAlpha = preview ? 0.85 : 0.95
        for (let x = 0; x < w; x += 2) {
          const a = Math.floor(x / w * data.length), b = Math.max(a + 1, Math.floor((x + 2) / w * data.length))
          let p = 0
          for (let j = a; j < Math.min(b, data.length); j++) p = Math.max(p, data[j])
          const bar = Math.max(1, p * row * 0.83)
          ctx.fillRect(x, y - bar / 2, 1.4, bar)
        }
        ctx.globalAlpha = 1
      })
    }
    const observer = new ResizeObserver(draw)
    observer.observe(host); draw()
    return () => observer.disconnect()
  }, [names, peaks, preview])
  function pointer(e: React.PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    const t = Math.max(0, Math.min(length, (e.clientX - rect.left) / rect.width * length))
    if (dragging.current === 'start') onRegion(Math.max(0, Math.min(t, end - 0.05)), end)
    else if (dragging.current === 'end') onRegion(start, Math.max(t, start + 0.05))
    else if (dragging.current === 'seek') onSeek(t)
  }
  return <section className="panel timeline-panel">
    <div className="section-heading"><div><div className="eyebrow">02 / TIMELINE</div><h2>Waveform editor</h2></div>
      <div className="timeline-actions">
        <button className="drum-viz-btn" onClick={onOpenDrumViz} title="Open Studio Visualizer (Drums, Key, Chords, Piano, Guitar & Synced Lyrics)">
          <Drum size={14} /> Studio Visualizer
        </button>
        <div className="timeline-tag"><AudioWaveform size={15}/>{preview ? 'Preview' : looping ? 'Loop active' : 'Multitrack'}</div>
      </div>
    </div>
    <div className="wave-frame">
      <div className="wave-labels"><div className="label-spacer">STEMS</div>{names.map(n => <div className="wave-label" key={n}><i style={{ background: stemInfo[n].color }}/>{stemInfo[n].label}</div>)}</div>
      <div className="wave-main">
        <div className="ruler">{Array.from({ length: 7 }, (_, i) => <span key={i}>{timecode(length * i / 6)}</span>)}</div>
        <div className="plot" ref={plot} style={{ '--rows': names.length } as React.CSSProperties}
          onPointerDown={e => {
            if (preview) return
            const handle = (e.target as HTMLElement).dataset.handle
            dragging.current = handle === 'start' || handle === 'end' ? handle : 'seek'
            e.currentTarget.setPointerCapture(e.pointerId); pointer(e)
          }}
          onPointerMove={e => { if (dragging.current) pointer(e) }}
          onPointerUp={() => { dragging.current = null }}
          onPointerCancel={() => { dragging.current = null }}>
          <canvas ref={canvas}/>
          <div className={'region ' + (looping ? 'looping' : '')} style={{ left: pct(left) + '%', width: (pct(right) - pct(left)) + '%' }}>
            <span data-handle="start" className="handle left"/><span data-handle="end" className="handle right"/>
          </div>
          <div className="playhead" style={{ left: pct(preview ? 0 : position) + '%' }}/>
        </div>
      </div>
    </div>
    <div className="timeline-foot"><span><i className="region-key"/> Trim region</span><span>{preview ? 'Import a track to edit the timeline' : timecode(start) + ' – ' + timecode(end) + ' · Drag handles to trim'}</span></div>
  </section>
}
