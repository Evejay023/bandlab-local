import { useEffect, useRef, useState } from 'react'
import { Drum, Pause, Play, Volume2, X, Activity } from 'lucide-react'
import { DRUM_PIECES, type DrumAnalysis, type DrumPiece } from '../audio/drumAnalyzer'
import { timecode } from '../api'

type Props = {
  open: boolean
  onClose: () => void
  analysis: DrumAnalysis
  trackName: string
  ready: boolean
  playing: boolean
  playbackRate: number
  drumsSoloed: boolean
  getTime: () => number
  onTogglePlay: () => void
  onRateChange: (r: number) => void
  onToggleSoloDrums: () => void
}

const PIECE_META = Object.fromEntries(DRUM_PIECES.map(p => [p.id, p])) as Record<DrumPiece, typeof DRUM_PIECES[number]>

// Top-down acoustic kit geometry in 460x360 SVG viewBox
const KIT_LAYOUT: Array<{
  id: DrumPiece
  cx: number
  cy: number
  r: number
  cymbal?: boolean
  label: string
}> = [
  { id: 'crash', cx: 105, cy: 74, r: 50, cymbal: true, label: 'CRASH' },
  { id: 'ride', cx: 365, cy: 84, r: 56, cymbal: true, label: 'RIDE' },
  { id: 'hihat', cx: 68, cy: 186, r: 40, cymbal: true, label: 'HI-HAT' },
  { id: 'kick', cx: 232, cy: 176, r: 58, label: 'KICK' },
  { id: 'rack_tom', cx: 192, cy: 112, r: 36, label: 'RACK TOM' },
  { id: 'snare', cx: 150, cy: 248, r: 44, label: 'SNARE' },
  { id: 'floor_tom', cx: 332, cy: 236, r: 48, label: 'FLOOR TOM' },
]

export function DrumVisualizerModal({
  open,
  onClose,
  analysis,
  trackName,
  ready,
  playing,
  playbackRate,
  drumsSoloed,
  getTime,
  onTogglePlay,
  onRateChange,
  onToggleSoloDrums,
}: Props) {
  const highwayRef = useRef<HTMLCanvasElement>(null)
  const padRefs = useRef<Partial<Record<DrumPiece, SVGGElement | null>>>({})
  const ringRefs = useRef<Partial<Record<DrumPiece, SVGCircleElement | null>>>({})
  const barRefs = useRef<Partial<Record<DrumPiece, HTMLDivElement | null>>>({})
  const badgeRefs = useRef<Partial<Record<DrumPiece, HTMLDivElement | null>>>({})
  const beatDotsRef = useRef<Array<HTMLSpanElement | null>>([])
  const timeElRef = useRef<HTMLSpanElement | null>(null)
  const [demoRunning, setDemoRunning] = useState(true)
  const demoStartRef = useRef(performance.now())

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  useEffect(() => {
    if (!open) return
    demoStartRef.current = performance.now()
    let raf = 0

    // Smooth visual decay state per drum piece
    const smooth: Record<DrumPiece, number> = {
      kick: 0, snare: 0, hihat: 0, rack_tom: 0, floor_tom: 0, crash: 0, ride: 0,
    }

    const tick = (now: number) => {
      const isDemo = analysis.mode === 'demo' || !ready
      const t = isDemo
        ? (demoRunning ? (((now - demoStartRef.current) / 1000) * playbackRate) % analysis.duration : 0)
        : getTime()

      if (timeElRef.current) timeElRef.current.textContent = timecode(t)

      // Update 4-beat tempo pulse dots
      const beatLen = 60 / Math.max(40, analysis.bpm)
      const beatIndex = Math.floor(t / beatLen) % 4
      const beatPhase = (t % beatLen) / beatLen
      const beatGlow = Math.max(0, 1 - beatPhase * 2.5)
      beatDotsRef.current.forEach((dot, idx) => {
        if (!dot) return
        const active = (playing || (isDemo && demoRunning)) && idx === beatIndex
        dot.style.opacity = active ? String(0.45 + beatGlow * 0.55) : '0.22'
        dot.style.transform = active ? `scale(${1 + beatGlow * 0.35})` : 'scale(1)'
      })

      // Read 100 Hz drum envelopes at current playback timestamp
      const frame = Math.max(0, Math.min(analysis.envelopes.kick.length - 1, Math.floor(t * analysis.frameRate)))
      const isActivePlayback = playing || (isDemo && demoRunning)

      for (const piece of DRUM_PIECES) {
        const raw = isActivePlayback ? (analysis.envelopes[piece.id][frame] || 0) : 0
        smooth[piece.id] = raw > smooth[piece.id] ? raw : smooth[piece.id] * 0.84
        const val = smooth[piece.id]

        const pad = padRefs.current[piece.id]
        if (pad) {
          const scale = 1 + val * 0.14
          pad.style.transform = `scale(${scale.toFixed(3)})`
          pad.style.filter = val > 0.14 ? `drop-shadow(0 0 ${Math.round(val * 22)}px ${piece.color})` : 'none'
        }
        const ring = ringRefs.current[piece.id]
        if (ring) {
          ring.style.opacity = val > 0.18 ? String(Math.min(0.95, val * 1.1)) : '0'
          ring.setAttribute('stroke-width', String((1.5 + val * 5).toFixed(1)))
        }
        const bar = barRefs.current[piece.id]
        if (bar) {
          bar.style.width = `${Math.round(val * 100)}%`
        }
        const badge = badgeRefs.current[piece.id]
        if (badge) {
          badge.classList.toggle('hit-hot', val > 0.28)
        }
      }

      // Render 7-Lane Rolling Drum Highway Canvas (looks ahead +2.4s)
      const canvas = highwayRef.current
      if (canvas) {
        const host = canvas.parentElement
        const w = host?.clientWidth || 500
        const h = host?.clientHeight || 340
        const dpr = window.devicePixelRatio || 1
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr)
          canvas.height = Math.round(h * dpr)
        }
        const ctx = canvas.getContext('2d')
        if (ctx) {
          ctx.save()
          ctx.scale(dpr, dpr)
          ctx.clearRect(0, 0, w, h)

          const labelW = 72
          const playX = labelW + 26
          const trackW = Math.max(80, w - playX - 12)
          const lookAhead = 2.4
          const rowH = h / DRUM_PIECES.length

          // Beat grid lines scrolling left
          ctx.strokeStyle = '#202431'
          ctx.lineWidth = 1
          const firstBeat = Math.floor(t / beatLen)
          for (let b = firstBeat; b < firstBeat + 12; b++) {
            const bt = b * beatLen
            const dt = bt - t
            if (dt < -0.25 || dt > lookAhead) continue
            const x = playX + (dt / lookAhead) * trackW
            ctx.beginPath()
            ctx.strokeStyle = b % 4 === 0 ? '#2f3548' : '#1d212c'
            ctx.moveTo(x, 0)
            ctx.lineTo(x, h)
            ctx.stroke()
          }

          // Lanes + labels
          DRUM_PIECES.forEach((p, idx) => {
            const y0 = idx * rowH
            const yc = y0 + rowH / 2
            ctx.fillStyle = idx % 2 === 0 ? '#12151d' : '#151822'
            ctx.fillRect(0, y0, labelW, rowH)

            ctx.strokeStyle = '#232836'
            ctx.beginPath()
            ctx.moveTo(0, y0 + rowH - 0.5)
            ctx.lineTo(w, y0 + rowH - 0.5)
            ctx.stroke()

            ctx.fillStyle = smooth[p.id] > 0.25 ? p.color : '#8f96a8'
            ctx.font = '700 10.5px Inter, "Segoe UI", sans-serif'
            ctx.textBaseline = 'middle'
            ctx.fillText(p.short, 10, yc)

            // Target hit receptor circle on playX
            const glow = smooth[p.id]
            ctx.beginPath()
            ctx.arc(playX, yc, 7 + glow * 4, 0, Math.PI * 2)
            ctx.fillStyle = glow > 0.22 ? p.color : '#1b202c'
            ctx.fill()
            ctx.strokeStyle = p.color
            ctx.lineWidth = 1.6
            ctx.stroke()
          })

          // Vertical NOW hit-line
          ctx.strokeStyle = 'rgba(169, 139, 255, 0.55)'
          ctx.lineWidth = 2
          ctx.beginPath()
          ctx.moveTo(playX, 0)
          ctx.lineTo(playX, h)
          ctx.stroke()

          // Draw rolling drum hits
          const laneIdx = Object.fromEntries(DRUM_PIECES.map((p, i) => [p.id, i])) as Record<DrumPiece, number>
          for (let i = 0; i < analysis.hits.length; i++) {
            const hit = analysis.hits[i]
            const dt = hit.time - t
            if (dt < -0.18) continue
            if (dt > lookAhead) break
            const x = playX + (dt / lookAhead) * trackW
            const yc = (laneIdx[hit.piece] + 0.5) * rowH
            const color = PIECE_META[hit.piece].color
            const r = 4.5 + hit.velocity * 4.5
            ctx.save()
            ctx.globalAlpha = dt < 0 ? Math.max(0, 1 + dt * 5) : 0.95
            ctx.fillStyle = color
            ctx.shadowColor = color
            ctx.shadowBlur = Math.abs(dt) < 0.08 ? 14 : 5
            ctx.beginPath()
            ctx.roundRect(x - r, yc - r * 0.72, r * 2, r * 1.44, 5)
            ctx.fill()
            ctx.restore()
          }

          ctx.restore()
        }
      }

      raf = requestAnimationFrame(tick)
    }

    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [open, analysis, ready, playing, playbackRate, demoRunning, getTime])

  if (!open) return null

  const effectiveBpm = Math.round(analysis.bpm * playbackRate)
  const isDemo = analysis.mode === 'demo' || !ready

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-card drum-viz-modal" role="dialog" aria-label="Live Drum Kit Visualizer">
        <div className="drum-viz-head">
          <div className="drum-viz-title">
            <div className="drum-viz-icon"><Drum size={18} /></div>
            <div>
              <strong>Live Drum Kit Visualizer</strong>
              <small>
                {trackName || 'Demo Groove — Load a song to analyze its real drums'}
                {' · '}
                {analysis.mode === 'isolated'
                  ? '✨ Ultra 14-Stem Isolated Drums'
                  : analysis.mode === 'spectral'
                  ? '🎛 Multi-Band Drum Analysis'
                  : '🎵 Interactive Preview'}
              </small>
            </div>
          </div>

          <div className="drum-viz-controls">
            <div className="bpm-pill" title="Detected song tempo × playback speed">
              <Activity size={14} />
              <strong>{effectiveBpm}</strong>
              <span>BPM</span>
              {playbackRate !== 1 && <em>({analysis.bpm} orig)</em>}
              <div className="beat-dots">
                {[0, 1, 2, 3].map(i => (
                  <span key={i} ref={el => { beatDotsRef.current[i] = el }} />
                ))}
              </div>
            </div>

            <span className="drum-time-pill" ref={timeElRef}>00:00</span>

            <button
              className="btn-accent sm-btn"
              onClick={() => { if (isDemo) setDemoRunning(d => !d); else onTogglePlay() }}
            >
              {(isDemo ? demoRunning : playing) ? <><Pause size={13} /> Pause</> : <><Play size={13} /> Play</>}
            </button>

            {ready && (
              <button
                className={'btn-ghost sm-btn ' + (drumsSoloed ? 'active-solo' : '')}
                onClick={onToggleSoloDrums}
                title="Solo drum stems for focused practice"
              >
                <Volume2 size={13} /> {drumsSoloed ? 'Drums Soloed' : 'Solo Drums'}
              </button>
            )}

            <div className="speed-pills">
              {[0.5, 0.75, 1, 1.25].map(r => (
                <button
                  key={r}
                  className={playbackRate === r ? 'active' : ''}
                  onClick={() => onRateChange(r)}
                >
                  {r}×
                </button>
              ))}
            </div>

            <button className="icon-close" onClick={onClose} aria-label="Close drum visualizer">
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="drum-viz-body">
          {/* Left: Top-Down Interactive SVG Acoustic Drum Kit */}
          <div className="drum-kit-stage">
            <div className="stage-label">LIVE DRUM KIT · TOP-DOWN VIEW</div>
            <svg viewBox="0 0 460 330" className="drum-kit-svg" aria-label="Acoustic Drum Kit">
              <defs>
                <radialGradient id="drumHead" cx="45%" cy="40%" r="60%">
                  <stop offset="0%" stopColor="#262b38" />
                  <stop offset="100%" stopColor="#141720" />
                </radialGradient>
                <radialGradient id="cymbalGrad" cx="45%" cy="40%" r="60%">
                  <stop offset="0%" stopColor="#353224" />
                  <stop offset="100%" stopColor="#1a1813" />
                </radialGradient>
              </defs>

              {/* Subtle stage floor shadow */}
              <ellipse cx="230" cy="185" rx="195" ry="125" fill="#0d0f15" opacity="0.65" />

              {KIT_LAYOUT.map(item => {
                const meta = PIECE_META[item.id]
                return (
                  <g
                    key={item.id}
                    ref={el => { padRefs.current[item.id] = el }}
                    style={{ transformOrigin: `${item.cx}px ${item.cy}px`, transition: 'transform 45ms ease-out' }}
                  >
                    {/* Shockwave ring */}
                    <circle
                      ref={el => { ringRefs.current[item.id] = el }}
                      cx={item.cx}
                      cy={item.cy}
                      r={item.r + 7}
                      fill="none"
                      stroke={meta.color}
                      strokeWidth="2"
                      opacity="0"
                    />
                    {/* Main drum shell / cymbal */}
                    <circle
                      cx={item.cx}
                      cy={item.cy}
                      r={item.r}
                      fill={item.cymbal ? 'url(#cymbalGrad)' : 'url(#drumHead)'}
                      stroke={meta.color}
                      strokeWidth={item.id === 'kick' ? 3.2 : 2.2}
                    />
                    {/* Inner detail ring */}
                    <circle
                      cx={item.cx}
                      cy={item.cy}
                      r={item.cymbal ? item.r * 0.24 : item.r * 0.78}
                      fill={item.cymbal ? meta.color : 'none'}
                      fillOpacity={item.cymbal ? 0.22 : 0}
                      stroke={meta.color}
                      strokeOpacity="0.35"
                      strokeWidth="1"
                    />
                    <text
                      x={item.cx}
                      y={item.cy + 3}
                      textAnchor="middle"
                      fill="#eef1f8"
                      fontSize={item.r < 42 ? '9.5' : '11'}
                      fontWeight="800"
                      letterSpacing="0.8"
                    >
                      {item.label}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>

          {/* Right: 7-Lane Live Rolling Drum Hit Highway */}
          <div className="drum-highway-stage">
            <div className="stage-label">LIVE DRUM HIT TIMELINE · UPCOMING HITS →</div>
            <div className="drum-highway-wrap">
              <canvas ref={highwayRef} />
            </div>
          </div>
        </div>

        {/* Bottom: 7-Piece Live Velocity Meters */}
        <div className="drum-meters-strip">
          {DRUM_PIECES.map(p => (
            <div
              key={p.id}
              className="drum-meter-card"
              ref={el => { badgeRefs.current[p.id] = el }}
              style={{ '--drum-color': p.color } as React.CSSProperties}
            >
              <div className="drum-meter-top">
                <i style={{ background: p.color }} />
                <span>{p.label}</span>
              </div>
              <div className="drum-meter-track">
                <div
                  className="drum-meter-fill"
                  ref={el => { barRefs.current[p.id] = el }}
                  style={{ background: p.color }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
