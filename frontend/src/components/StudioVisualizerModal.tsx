import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  Drum,
  Edit3,
  Guitar,
  LayoutGrid,
  Mic2,
  Music2,
  Pause,
  Piano,
  Play,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  Wand2,
  X,
} from 'lucide-react'
import { DRUM_PIECES, type DrumAnalysis, type DrumPiece } from '../audio/drumAnalyzer'
import {
  NOTE_NAMES,
  findChordAtTime,
  findChordsInRange,
  getBassRoot,
  getGuitarVoicing,
  noteLabel,
  shouldUseFlats,
  type ChordSegment,
  type HarmonyAnalysis,
  type InstrumentGroup,
} from '../audio/harmonyAnalyzer'
import { API_URL, timecode } from '../api'
import type { Preset } from './StemMixer'

export type VisualizerTab = 'all' | 'drums' | 'piano' | 'guitar' | 'lyrics'

type LyricWord = { word: string; start: number; end: number }
type LyricLine = { time: number; end?: number; text: string; words?: LyricWord[]; anchored?: boolean }
export type LyricsPayload = {
  version?: number
  query?: string
  source?: string
  vocal_synced?: boolean
  mms_refined?: boolean
  sync_confidence?: number
  offset_sec?: number
  track_name?: string
  artist_name?: string
  synced?: boolean
  lines: LyricLine[]
  raw?: string
}

type Props = {
  open: boolean
  initialTab?: VisualizerTab
  onClose: () => void
  jobId: string | null
  trackName: string
  drumAnalysis: DrumAnalysis
  harmonyAnalysis: HarmonyAnalysis
  originalKeyRoot: number
  analyzingBackend: boolean
  preloadedLyrics: LyricsPayload | null
  lyricsLoadingExternal: boolean
  autoSyncState?: { active: boolean; attempt: number; maxAttempts: number; detail: string }
  onTakeManualLyricsControl?: () => void
  onLyricsUpdated: (data: LyricsPayload) => void
  ready: boolean
  playing: boolean
  playbackRate: number
  transpose: number
  activePreset: Preset | null
  getTime: () => number
  onSeek: (sec: number) => void
  onTogglePlay: () => void
  onRateChange: (r: number) => void
  onTransposeChange: (st: number) => void
  onApplyPreset: (p: Preset) => void
}

const PIECE_META = Object.fromEntries(DRUM_PIECES.map(p => [p.id, p])) as Record<DrumPiece, typeof DRUM_PIECES[number]>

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

const BAND_METERS: Array<{ id: InstrumentGroup; label: string; color: string }> = [
  { id: 'vocals', label: 'Vocals', color: '#a98bff' },
  { id: 'drums', label: 'Drums', color: '#f97316' },
  { id: 'bass', label: 'Bass', color: '#2dd4bf' },
  { id: 'guitar', label: 'Guitar', color: '#fb7185' },
  { id: 'piano', label: 'Piano', color: '#60a5fa' },
  { id: 'other', label: 'Synth / Other', color: '#c084fc' },
]

// 3 octaves C3..B5 (36 semitones)
const WHITE_OFFSETS = [0, 2, 4, 5, 7, 9, 11]
const BLACK_KEYS = [
  { pc: 1, pos: 0.7 },
  { pc: 3, pos: 1.7 },
  { pc: 6, pos: 3.7 },
  { pc: 8, pos: 4.7 },
  { pc: 10, pos: 5.7 },
]

function PianoKeyboardSVG({ chord, compact }: { chord: ChordSegment | null; compact?: boolean }) {
  const octaves = compact ? 2 : 3
  const whiteCount = octaves * 7
  const keyW = 28
  const keyH = compact ? 96 : 126
  const width = whiteCount * keyW
  const activeSet = new Set(chord?.pitchClasses || [])
  const rootPc = chord?.root ?? -1

  return (
    <svg viewBox={`0 0 ${width} ${keyH}`} className="viz-piano-svg" aria-label="Piano chord keyboard">
      {Array.from({ length: octaves }).map((_, oct) =>
        WHITE_OFFSETS.map((pc, wi) => {
          const x = (oct * 7 + wi) * keyW
          const isRoot = pc === rootPc
          const isActive = activeSet.has(pc)
          const fill = isRoot ? '#a98bff' : isActive ? '#38bdf8' : '#e9ecf4'
          return (
            <g key={`w-${oct}-${pc}`}>
              <rect
                x={x + 0.5}
                y={0.5}
                width={keyW - 1}
                height={keyH - 1}
                rx={3}
                fill={fill}
                stroke="#1c202b"
                strokeWidth="1"
              />
              <text
                x={x + keyW / 2}
                y={keyH - 9}
                textAnchor="middle"
                fontSize="9.5"
                fontWeight={isActive ? '800' : '600'}
                fill={isActive ? '#101218' : '#5b6274'}
              >
                {NOTE_NAMES[pc]}
              </text>
            </g>
          )
        })
      )}
      {Array.from({ length: octaves }).map((_, oct) =>
        BLACK_KEYS.map(({ pc, pos }) => {
          const x = (oct * 7 + pos) * keyW
          const isRoot = pc === rootPc
          const isActive = activeSet.has(pc)
          const fill = isRoot ? '#c4b5fd' : isActive ? '#7dd3fc' : '#1b1f2a'
          return (
            <g key={`b-${oct}-${pc}`}>
              <rect
                x={x}
                y={0}
                width={keyW * 0.62}
                height={keyH * 0.6}
                rx={3}
                fill={fill}
                stroke="#0c0e14"
                strokeWidth="1"
              />
              {isActive && (
                <text
                  x={x + keyW * 0.31}
                  y={keyH * 0.48}
                  textAnchor="middle"
                  fontSize="8"
                  fontWeight="800"
                  fill="#0f1219"
                >
                  {NOTE_NAMES[pc]}
                </text>
              )}
            </g>
          )
        })
      )}
    </svg>
  )
}

function GuitarFretboardSVG({ chord, compact }: { chord: ChordSegment | null; compact?: boolean }) {
  const voicing = chord ? getGuitarVoicing(chord.root, chord.quality) : { frets: [-1, 3, 2, 0, 1, 0] as [number, number, number, number, number, number], baseFret: 1 }
  const strings = ['E', 'A', 'D', 'G', 'B', 'e']
  const baseFret = voicing.baseFret
  const fretsToShow = 5
  const padL = 34
  const padT = 32
  const strGap = compact ? 24 : 30
  const fretGap = compact ? 28 : 34
  const w = padL * 2 + strGap * 5
  const h = padT + fretGap * fretsToShow + 24

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="viz-guitar-svg" aria-label="Guitar chord diagram">
      {/* Fret position indicator */}
      {baseFret > 1 && (
        <text x={10} y={padT + fretGap * 0.65} fill="#c4b5fd" fontSize="11" fontWeight="800">
          {baseFret}fr
        </text>
      )}
      {/* Nut or top fret */}
      <line
        x1={padL}
        y1={padT}
        x2={padL + strGap * 5}
        y2={padT}
        stroke={baseFret === 1 ? '#e6e9f4' : '#3a4155'}
        strokeWidth={baseFret === 1 ? 4 : 1.5}
      />
      {/* Fret wires */}
      {Array.from({ length: fretsToShow }).map((_, i) => (
        <line
          key={`f-${i}`}
          x1={padL}
          y1={padT + (i + 1) * fretGap}
          x2={padL + strGap * 5}
          y2={padT + (i + 1) * fretGap}
          stroke="#2f3648"
          strokeWidth="1.4"
        />
      ))}
      {/* Strings + labels + open/muted markers */}
      {strings.map((name, s) => {
        const x = padL + s * strGap
        const f = voicing.frets[s]
        return (
          <g key={name + s}>
            <line x1={x} y1={padT} x2={x} y2={padT + fretsToShow * fretGap} stroke="#525b72" strokeWidth={1.9 - s * 0.16} />
            <text x={x} y={padT + fretsToShow * fretGap + 16} textAnchor="middle" fill="#8b93a8" fontSize="10" fontWeight="700">
              {name}
            </text>
            {f === -1 && (
              <text x={x} y={padT - 11} textAnchor="middle" fill="#fb7185" fontSize="12" fontWeight="800">×</text>
            )}
            {f === 0 && (
              <circle cx={x} cy={padT - 15} r={5} fill="none" stroke="#6ee7b7" strokeWidth="1.8" />
            )}
          </g>
        )
      })}
      {/* Barre indicator */}
      {voicing.barre && (
        <rect
          x={padL - 7}
          y={padT + (voicing.barre - baseFret + 0.5) * fretGap - 7}
          width={strGap * 5 + 14}
          height={14}
          rx={7}
          fill="#a98bff"
          opacity="0.35"
        />
      )}
      {/* Finger dots */}
      {voicing.frets.map((f, s) => {
        if (f <= 0) return null
        const rel = f - baseFret + 1
        if (rel < 1 || rel > fretsToShow) return null
        const cx = padL + s * strGap
        const cy = padT + (rel - 0.5) * fretGap
        return (
          <g key={`dot-${s}`}>
            <circle cx={cx} cy={cy} r={compact ? 7.5 : 9} fill="#a98bff" stroke="#141720" strokeWidth="1.5" />
            <text x={cx} y={cy + 3.5} textAnchor="middle" fill="#141022" fontSize="9.5" fontWeight="800">
              {f}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function StudioVisualizerModal({
  open,
  initialTab = 'drums',
  onClose,
  jobId,
  trackName,
  drumAnalysis,
  harmonyAnalysis,
  originalKeyRoot,
  analyzingBackend,
  preloadedLyrics,
  lyricsLoadingExternal,
  autoSyncState,
  onTakeManualLyricsControl,
  onLyricsUpdated,
  ready,
  playing,
  playbackRate,
  transpose,
  activePreset,
  getTime,
  onSeek,
  onTogglePlay,
  onRateChange,
  onTransposeChange,
  onApplyPreset,
}: Props) {
  const [tab, setTab] = useState<VisualizerTab>(initialTab)
  const [demoRunning, setDemoRunning] = useState(true)
  const [liveTime, setLiveTime] = useState(0)

  // Lyrics state (hydrated automatically from preloadedLyrics!)
  const [lyrics, setLyrics] = useState<LyricsPayload | null>(preloadedLyrics)
  const [lyricsLoading, setLyricsLoading] = useState(false)
  const [lyricsSyncStatus, setLyricsSyncStatus] = useState('')
  const [lyricsQuery, setLyricsQuery] = useState(preloadedLyrics?.query || '')
  const [syncOffset, setSyncOffset] = useState<number>(preloadedLyrics?.offset_sec || 0)
  const [editingLyrics, setEditingLyrics] = useState(false)
  const [alignOnSave, setAlignOnSave] = useState(true)
  const [customLyricsText, setCustomLyricsText] = useState(preloadedLyrics?.raw || '')

  useEffect(() => {
    setLyrics(preloadedLyrics)
    if (preloadedLyrics?.query) setLyricsQuery(preloadedLyrics.query)
    if (preloadedLyrics?.raw !== undefined) setCustomLyricsText(preloadedLyrics.raw)
    setSyncOffset(preloadedLyrics?.offset_sec || 0)
  }, [preloadedLyrics])

  const highwayRef = useRef<HTMLCanvasElement>(null)
  const padRefs = useRef<Partial<Record<DrumPiece, SVGGElement | null>>>({})
  const ringRefs = useRef<Partial<Record<DrumPiece, SVGCircleElement | null>>>({})
  const barRefs = useRef<Partial<Record<DrumPiece, HTMLDivElement | null>>>({})
  const badgeRefs = useRef<Partial<Record<DrumPiece, HTMLDivElement | null>>>({})
  const bandBarRefs = useRef<Partial<Record<InstrumentGroup, HTMLDivElement | null>>>({})
  const beatDotsRef = useRef<Array<HTMLSpanElement | null>>([])
  const timeElRef = useRef<HTMLSpanElement | null>(null)
  const activeLyricRef = useRef<HTMLButtonElement | null>(null)
  const demoStartRef = useRef(performance.now())
  const lastUiSyncRef = useRef(0)

  useEffect(() => {
    if (open) setTab(initialTab)
  }, [open, initialTab])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  // Auto-fetch lyrics if modal opens and preloadedLyrics not yet fetched
  useEffect(() => {
    if (!open || !jobId || preloadedLyrics || lyricsLoadingExternal) return
    const ctrl = new AbortController()
    setLyricsLoading(true)
    fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}/lyrics`, { signal: ctrl.signal })
      .then(r => (r.ok ? r.json() : null))
      .then((data: LyricsPayload | null) => {
        if (data) {
          setLyrics(data)
          onLyricsUpdated(data)
          setLyricsQuery(data.query || '')
          setCustomLyricsText(data.raw || '')
        }
      })
      .catch(() => { /* aborted or offline */ })
      .finally(() => setLyricsLoading(false))
    return () => ctrl.abort()
  }, [open, jobId, preloadedLyrics, lyricsLoadingExternal, onLyricsUpdated])

  async function searchLyrics(refresh = true) {
    if (!jobId) return
    onTakeManualLyricsControl?.()
    setLyricsLoading(true)
    setLyricsSyncStatus('Finding & locking lyrics to vocal stem…')
    try {
      const qs = new URLSearchParams()
      if (lyricsQuery.trim()) qs.set('q', lyricsQuery.trim())
      if (refresh) qs.set('refresh', 'true')
      const res = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}/lyrics?${qs.toString()}`)
      if (res.ok) {
        const data: LyricsPayload = await res.json()
        setLyrics(data)
        onLyricsUpdated(data)
        setSyncOffset(data.offset_sec || 0)
        setCustomLyricsText(data.raw || '')
      }
    } finally {
      setLyricsLoading(false)
      setLyricsSyncStatus('')
    }
  }

  async function resyncLyricsToVocals(mode: 'align' | 'whisper_only') {
    if (!jobId) return
    onTakeManualLyricsControl?.()
    setLyricsLoading(true)
    setLyricsSyncStatus(
      mode === 'whisper_only'
        ? 'Transcribing directly from isolated vocal stem…'
        : 'Forced-aligning lyrics to isolated vocal stem…',
    )
    try {
      const res = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}/lyrics/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode, force_transcribe: false }),
      })
      if (res.ok) {
        const data: LyricsPayload = await res.json()
        setLyrics(data)
        onLyricsUpdated(data)
        setSyncOffset(data.offset_sec || 0)
        setCustomLyricsText(data.raw || '')
      }
    } finally {
      setLyricsLoading(false)
      setLyricsSyncStatus('')
    }
  }

  async function nudgeSyncOffset(deltaOrReset: number, isReset = false) {
    onTakeManualLyricsControl?.()
    const next = isReset ? 0 : Math.round(Math.max(-30, Math.min(30, syncOffset + deltaOrReset)) * 100) / 100
    setSyncOffset(next)
    if (!jobId) return
    try {
      const res = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}/lyrics/offset`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offset_sec: next }),
      })
      if (res.ok) {
        const data: LyricsPayload = await res.json()
        setLyrics(data)
        onLyricsUpdated(data)
      }
    } catch { /* ignore network hiccup */ }
  }

  async function saveCustomLyrics() {
    if (!jobId) return
    setLyricsLoading(true)
    setLyricsSyncStatus(alignOnSave ? 'Aligning your lyrics to the isolated vocal stem…' : 'Saving lyrics…')
    try {
      const res = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}/lyrics`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          raw_text: customLyricsText,
          query: lyricsQuery,
          align_to_vocals: alignOnSave,
        }),
      })
      if (res.ok) {
        const data: LyricsPayload = await res.json()
        setLyrics(data)
        onLyricsUpdated(data)
        setSyncOffset(data.offset_sec || 0)
        setCustomLyricsText(data.raw || '')
        setEditingLyrics(false)
      }
    } finally {
      setLyricsLoading(false)
      setLyricsSyncStatus('')
    }
  }

  // Main 60 FPS visual loop (direct DOM for drums & meters + throttled 10 Hz sync for chord/lyric UI)
  useEffect(() => {
    if (!open) return
    demoStartRef.current = performance.now()
    let raf = 0

    const smooth: Record<DrumPiece, number> = {
      kick: 0, snare: 0, hihat: 0, rack_tom: 0, floor_tom: 0, crash: 0, ride: 0,
    }

    const tick = (now: number) => {
      const isDemo = drumAnalysis.mode === 'demo' || !ready
      const t = isDemo
        ? (demoRunning ? (((now - demoStartRef.current) / 1000) * playbackRate) % drumAnalysis.duration : 0)
        : getTime()

      if (timeElRef.current) timeElRef.current.textContent = timecode(t)

      // Update React chord/lyric state at 30 Hz (33ms) on Lyrics tab for instant fast-singing karaoke, 10 Hz elsewhere
      const syncIntervalMs = tab === 'lyrics' ? 33 : 100
      if (now - lastUiSyncRef.current > syncIntervalMs) {
        lastUiSyncRef.current = now
        setLiveTime(t)
      }

      const isActivePlayback = playing || (isDemo && demoRunning)
      const beatLen = 60 / Math.max(40, drumAnalysis.bpm)
      const beatIndex = Math.floor(t / beatLen) % 4
      const beatPhase = (t % beatLen) / beatLen
      const beatGlow = Math.max(0, 1 - beatPhase * 2.5)
      beatDotsRef.current.forEach((dot, idx) => {
        if (!dot) return
        const active = isActivePlayback && idx === beatIndex
        dot.style.opacity = active ? String(0.45 + beatGlow * 0.55) : '0.22'
        dot.style.transform = active ? `scale(${1 + beatGlow * 0.35})` : 'scale(1)'
      })

      // Update drum kit pieces (used in Drums tab)
      const frame = Math.max(0, Math.min(drumAnalysis.envelopes.kick.length - 1, Math.floor(t * drumAnalysis.frameRate)))
      for (const piece of DRUM_PIECES) {
        const raw = isActivePlayback ? (drumAnalysis.envelopes[piece.id][frame] || 0) : 0
        smooth[piece.id] = raw > smooth[piece.id] ? raw : smooth[piece.id] * 0.84
        const val = smooth[piece.id]

        const pad = padRefs.current[piece.id]
        if (pad) {
          pad.style.transform = `scale(${(1 + val * 0.14).toFixed(3)})`
          pad.style.filter = val > 0.14 ? `drop-shadow(0 0 ${Math.round(val * 22)}px ${piece.color})` : 'none'
        }
        const ring = ringRefs.current[piece.id]
        if (ring) {
          ring.style.opacity = val > 0.18 ? String(Math.min(0.95, val * 1.1)) : '0'
          ring.setAttribute('stroke-width', String((1.5 + val * 5).toFixed(1)))
        }
        const bar = barRefs.current[piece.id]
        if (bar) bar.style.width = `${Math.round(val * 100)}%`
        const badge = badgeRefs.current[piece.id]
        if (badge) badge.classList.toggle('hit-hot', val > 0.28)
      }

      // Update All-In-One band instrument energy bars
      const hFrame = Math.max(0, Math.min(harmonyAnalysis.instrumentEnvelopes.vocals.length - 1, Math.floor(t * harmonyAnalysis.frameRate)))
      for (const bm of BAND_METERS) {
        const el = bandBarRefs.current[bm.id]
        if (el) {
          const level = isActivePlayback ? (harmonyAnalysis.instrumentEnvelopes[bm.id][hFrame] || 0) : 0
          el.style.width = `${Math.round(level * 100)}%`
        }
      }

      // Draw 7-lane rolling Drum Highway canvas when visible
      const canvas = highwayRef.current
      if (canvas) {
        const host = canvas.parentElement
        const w = host?.clientWidth || 500
        const h = host?.clientHeight || 320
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

          const firstBeat = Math.floor(t / beatLen)
          for (let b = firstBeat; b < firstBeat + 12; b++) {
            const dt = b * beatLen - t
            if (dt < -0.25 || dt > lookAhead) continue
            const x = playX + (dt / lookAhead) * trackW
            ctx.beginPath()
            ctx.strokeStyle = b % 4 === 0 ? '#2f3548' : '#1d212c'
            ctx.lineWidth = 1
            ctx.moveTo(x, 0)
            ctx.lineTo(x, h)
            ctx.stroke()
          }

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

            const glow = smooth[p.id]
            ctx.beginPath()
            ctx.arc(playX, yc, 7 + glow * 4, 0, Math.PI * 2)
            ctx.fillStyle = glow > 0.22 ? p.color : '#1b202c'
            ctx.fill()
            ctx.strokeStyle = p.color
            ctx.lineWidth = 1.6
            ctx.stroke()
          })

          ctx.strokeStyle = 'rgba(169, 139, 255, 0.55)'
          ctx.lineWidth = 2
          ctx.beginPath()
          ctx.moveTo(playX, 0)
          ctx.lineTo(playX, h)
          ctx.stroke()

          const laneIdx = Object.fromEntries(DRUM_PIECES.map((p, i) => [p.id, i])) as Record<DrumPiece, number>
          for (let i = 0; i < drumAnalysis.hits.length; i++) {
            const hit = drumAnalysis.hits[i]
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
  }, [open, tab, drumAnalysis, harmonyAnalysis, ready, playing, playbackRate, demoRunning, getTime])

  const chordInfo = useMemo(() => findChordAtTime(harmonyAnalysis.segments, liveTime), [harmonyAnalysis.segments, liveTime])
  const currentChord = chordInfo.current
  const nextChord = chordInfo.next
  const bassRoot = useMemo(() => (currentChord ? getBassRoot(currentChord.root) : null), [currentChord])

  // Effective lyrics clock = live audio time + user syncOffset (positive offset makes lyrics appear earlier)
  const lyricsClock = liveTime + syncOffset

  const activeLyricIndex = useMemo(() => {
    const lines = lyrics?.lines || []
    if (!lines.length) return -1
    let idx = -1
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].time <= lyricsClock + 0.08) idx = i
      else break
    }
    return idx
  }, [lyrics, lyricsClock])

  useEffect(() => {
    if (tab === 'lyrics' && activeLyricRef.current) {
      activeLyricRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [activeLyricIndex, tab])

  if (!open) return null

  const effectiveBpm = Math.round((harmonyAnalysis.bpm || drumAnalysis.bpm) * playbackRate)
  const isDemo = drumAnalysis.mode === 'demo' || !ready
  const lyricLines = lyrics?.lines || []
  const isFetchingLyrics = lyricsLoading || lyricsLoadingExternal
  const currentLyric = activeLyricIndex >= 0 ? lyricLines[activeLyricIndex]?.text : ''
  const nextLyric = activeLyricIndex + 1 < lyricLines.length ? lyricLines[activeLyricIndex + 1]?.text : ''

  function selectTargetKeyRoot(targetRoot: number) {
    let diff = ((targetRoot - originalKeyRoot) % 12 + 12) % 12
    if (diff > 6) diff -= 12
    onTransposeChange(diff)
  }

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-card drum-viz-modal" role="dialog" aria-label="BandLab Studio Visualizer">
        {/* Top Studio Bar */}
        <div className="drum-viz-head">
          <div className="drum-viz-title">
            <div className="drum-viz-icon"><Music2 size={18} /></div>
            <div>
              <strong>Studio Visualizer Package</strong>
              <small>
                {trackName || 'Demo Groove — Load any separated song for live Key, Chords, Drums & Lyrics'}
                {harmonyAnalysis.mode === 'nnls_viterbi_v3' || harmonyAnalysis.mode === 'nnls_viterbi_v2'
                  ? ' · ✨ Studio NNLS+Bass Chords'
                  : harmonyAnalysis.mode === 'cqt_viterbi'
                    ? ' · ✨ Studio CQT+Viterbi Chords'
                    : analyzingBackend
                      ? ' · Analyzing studio chords…'
                      : ''}
              </small>
            </div>
          </div>

          <div className="drum-viz-controls">
            {/* Dynamic Live Key & Whole-Song Transpose Control */}
            <div className={'key-pill transpose-box ' + (transpose !== 0 ? 'shifted' : '')} title="Transpose entire song live (Audio + All Chords + Lyrics!) — Drums stay natural">
              <span>KEY</span>
              <button disabled={!ready || transpose <= -6} onClick={() => onTransposeChange(transpose - 1)} aria-label="Transpose down">−</button>
              <select
                aria-label="Select song key"
                value={harmonyAnalysis.keyRoot}
                disabled={!ready}
                onChange={e => selectTargetKeyRoot(Number(e.target.value))}
              >
                {NOTE_NAMES.map((_, idx) => (
                  <option key={idx} value={idx}>
                    {noteLabel(idx, shouldUseFlats(idx, harmonyAnalysis.keyMode))} {harmonyAnalysis.keyMode}
                  </option>
                ))}
              </select>
              <button disabled={!ready || transpose >= 6} onClick={() => onTransposeChange(transpose + 1)} aria-label="Transpose up">+</button>
              {transpose !== 0 && (
                <button className="reset-st" onClick={() => onTransposeChange(0)} title="Reset to original key">
                  {transpose > 0 ? `+${transpose}` : transpose} ↺
                </button>
              )}
            </div>

            <div className="bpm-pill" title="Detected song tempo × playback speed">
              <Activity size={13} />
              <strong>{effectiveBpm}</strong>
              <span>BPM</span>
              <div className="beat-dots">
                {[0, 1, 2, 3].map(i => (
                  <span key={i} ref={el => { beatDotsRef.current[i] = el }} />
                ))}
              </div>
            </div>

            <div className="chord-live-pill" title="Current & Upcoming Chord">
              <strong>{currentChord?.chord || '—'}</strong>
              {nextChord && <small>→ {nextChord.chord}</small>}
            </div>

            <span className="drum-time-pill" ref={timeElRef}>00:00</span>

            <button
              className="btn-accent sm-btn"
              onClick={() => { if (isDemo) setDemoRunning(d => !d); else onTogglePlay() }}
            >
              {(isDemo ? demoRunning : playing) ? <><Pause size={13} /> Pause</> : <><Play size={13} /> Play</>}
            </button>

            <div className="speed-pills">
              {[0.5, 0.75, 1, 1.25].map(r => (
                <button key={r} className={playbackRate === r ? 'active' : ''} onClick={() => onRateChange(r)}>
                  {r}×
                </button>
              ))}
            </div>

            <button className="icon-close" onClick={onClose} aria-label="Close visualizer">
              <X size={16} />
            </button>
          </div>
        </div>

        {/* Tab Bar + Quick Instrument Solo Bar */}
        <div className="viz-subbar">
          <div className="viz-tabs">
            <button className={tab === 'drums' ? 'active' : ''} onClick={() => setTab('drums')}>
              <Drum size={13} /> Drums
            </button>
            <button className={tab === 'piano' ? 'active' : ''} onClick={() => setTab('piano')}>
              <Piano size={13} /> Piano & Chords
            </button>
            <button className={tab === 'guitar' ? 'active' : ''} onClick={() => setTab('guitar')}>
              <Guitar size={13} /> Guitar & Bass
            </button>
            <button className={tab === 'lyrics' ? 'active' : ''} onClick={() => setTab('lyrics')}>
              <Mic2 size={13} /> Synced Lyrics
            </button>
            <button className={tab === 'all' ? 'active' : ''} onClick={() => setTab('all')}>
              <LayoutGrid size={13} /> All-In-One Stage
            </button>
          </div>

          {ready && (
            <div className="viz-solo-bar">
              <span>Quick Solo:</span>
              {(['Full Mix', 'Drums Only', 'Piano Only', 'Guitar Only', 'Bass Only', 'All Vocals (Acapella)'] as Preset[]).map(p => (
                <button
                  key={p}
                  className={activePreset === p ? 'active' : ''}
                  onClick={() => onApplyPreset(p)}
                >
                  {p.replace(' Only', '').replace(' (Acapella)', '')}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* TAB 1: DRUMS */}
        {tab === 'drums' && (
          <>
            <div className="drum-viz-body">
              <div className="drum-kit-stage">
                <div className="stage-label">
                  LIVE DRUM KIT · {drumAnalysis.mode === 'isolated' ? 'ULTRA 14-STEM ISOLATED' : drumAnalysis.mode === 'spectral' ? 'MULTI-BAND ANALYSIS' : 'DEMO PREVIEW'}
                </div>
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
                  <ellipse cx="230" cy="185" rx="195" ry="125" fill="#0d0f15" opacity="0.65" />
                  {KIT_LAYOUT.map(item => {
                    const meta = PIECE_META[item.id]
                    return (
                      <g
                        key={item.id}
                        ref={el => { padRefs.current[item.id] = el }}
                        style={{ transformOrigin: `${item.cx}px ${item.cy}px`, transition: 'transform 45ms ease-out' }}
                      >
                        <circle ref={el => { ringRefs.current[item.id] = el }} cx={item.cx} cy={item.cy} r={item.r + 7} fill="none" stroke={meta.color} strokeWidth="2" opacity="0" />
                        <circle cx={item.cx} cy={item.cy} r={item.r} fill={item.cymbal ? 'url(#cymbalGrad)' : 'url(#drumHead)'} stroke={meta.color} strokeWidth={item.id === 'kick' ? 3.2 : 2.2} />
                        <circle cx={item.cx} cy={item.cy} r={item.cymbal ? item.r * 0.24 : item.r * 0.78} fill={item.cymbal ? meta.color : 'none'} fillOpacity={item.cymbal ? 0.22 : 0} stroke={meta.color} strokeOpacity="0.35" strokeWidth="1" />
                        <text x={item.cx} y={item.cy + 3} textAnchor="middle" fill="#eef1f8" fontSize={item.r < 42 ? '9.5' : '11'} fontWeight="800" letterSpacing="0.8">
                          {item.label}
                        </text>
                      </g>
                    )
                  })}
                </svg>
              </div>
              <div className="drum-highway-stage">
                <div className="stage-label">LIVE DRUM HIT TIMELINE · UPCOMING HITS →</div>
                <div className="drum-highway-wrap"><canvas ref={highwayRef} /></div>
              </div>
            </div>
            <div className="drum-meters-strip">
              {DRUM_PIECES.map(p => (
                <div key={p.id} className="drum-meter-card" ref={el => { badgeRefs.current[p.id] = el }} style={{ '--drum-color': p.color } as React.CSSProperties}>
                  <div className="drum-meter-top"><i style={{ background: p.color }} /><span>{p.label}</span></div>
                  <div className="drum-meter-track"><div className="drum-meter-fill" ref={el => { barRefs.current[p.id] = el }} style={{ background: p.color }} /></div>
                </div>
              ))}
            </div>
          </>
        )}

        {/* TAB 2: PIANO & CHORDS */}
        {tab === 'piano' && (
          <div className="viz-pane-stack">
            <div className="chord-hero-row">
              <div className="chord-hero-card current">
                <span className="stage-label">NOW PLAYING CHORD</span>
                <div className="chord-big">{currentChord?.chord || '—'}</div>
                <small>
                  Notes: {(currentChord?.pitchClasses || []).map(pc => NOTE_NAMES[pc]).join(' · ') || '—'}
                </small>
              </div>
              <div className="chord-hero-card">
                <span className="stage-label">UP NEXT</span>
                <div className="chord-big next">{nextChord?.chord || 'End'}</div>
                <small>
                  {nextChord ? `In ${Math.max(0, nextChord.start - liveTime).toFixed(1)}s` : 'End of track'}
                </small>
              </div>
              <div className="chord-hero-card">
                <span className="stage-label">DETECTED KEY & TEMPO</span>
                <div className="chord-big next">{harmonyAnalysis.key}</div>
                <small>{effectiveBpm} BPM · {harmonyAnalysis.segments.length} chord changes</small>
              </div>
            </div>

            <div className="drum-kit-stage">
              <div className="stage-label">3-OCTAVE LIVE PIANO KEYBOARD (PURPLE = ROOT · CYAN = CHORD TONES)</div>
              <PianoKeyboardSVG chord={currentChord} />
            </div>

            <div className="drum-kit-stage">
              <div className="stage-label">INTERACTIVE CHORD TIMELINE (CLICK ANY CHORD TO JUMP)</div>
              <div className="chord-strip">
                {harmonyAnalysis.segments.map((seg, i) => (
                  <button
                    key={`${seg.start}-${i}`}
                    className={'chord-chip ' + (i === chordInfo.index ? 'active' : '')}
                    onClick={() => { if (ready) onSeek(seg.start) }}
                  >
                    <strong>{seg.chord}</strong>
                    <small>{timecode(seg.start)}</small>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: GUITAR & BASS */}
        {tab === 'guitar' && (
          <div className="viz-two-col">
            <div className="drum-kit-stage" style={{ alignItems: 'center' }}>
              <div className="stage-label" style={{ alignSelf: 'flex-start' }}>
                LIVE GUITAR FRETBOARD — {currentChord?.chord || '—'}
              </div>
              <GuitarFretboardSVG chord={currentChord} />
              <div className="guitar-legend">
                <span><b style={{ color: '#6ee7b7' }}>○</b> Open</span>
                <span><b style={{ color: '#fb7185' }}>×</b> Muted</span>
                <span><b style={{ color: '#a98bff' }}>●</b> Fret Number</span>
              </div>
            </div>

            <div className="viz-pane-stack">
              <div className="drum-kit-stage">
                <div className="stage-label">UP NEXT ON GUITAR — {nextChord?.chord || '—'}</div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                  <div style={{ width: 175, flex: 'none' }}>
                    <GuitarFretboardSVG chord={nextChord} compact />
                  </div>
                  <div>
                    <div className="chord-big next" style={{ fontSize: 32 }}>{nextChord?.chord || 'End'}</div>
                    <p style={{ fontSize: 12, color: '#9aa2b6', margin: '6px 0 0' }}>
                      {nextChord
                        ? `Get fingers ready in ${Math.max(0, nextChord.start - liveTime).toFixed(1)}s`
                        : 'Last chord of the song'}
                    </p>
                  </div>
                </div>
              </div>

              <div className="drum-kit-stage">
                <div className="stage-label">4-STRING BASS ROOT GUIDE (E · A · D · G)</div>
                <div className="bass-guide-box">
                  <div className="bass-root-big">{currentChord ? NOTE_NAMES[currentChord.root] : '—'}</div>
                  <div>
                    <strong>
                      {bassRoot
                        ? `${bassRoot.stringName} String · ${bassRoot.fret === 0 ? 'Open (0)' : `Fret ${bassRoot.fret}`}`
                        : 'Load a track'}
                    </strong>
                    <small style={{ display: 'block', color: '#959db2', marginTop: 3 }}>
                      Song Key: {harmonyAnalysis.key} · Follow root note on Kick hits!
                    </small>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: SYNCED LYRICS */}
        {tab === 'lyrics' && (
          <div className="viz-pane-stack" style={{ flex: 1, minHeight: 0 }}>
            <div className="lyrics-toolbar">
              <div className="lyrics-search-box">
                <Search size={13} />
                <input
                  type="text"
                  value={lyricsQuery}
                  onChange={e => setLyricsQuery(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter') void searchLyrics(true) }}
                  placeholder="Search song & artist for synced lyrics (e.g. Goodness of God Bethel)…"
                  disabled={!jobId}
                />
              </div>
              <button className="btn-ghost sm-btn" onClick={() => void searchLyrics(true)} disabled={!jobId || lyricsLoading}>
                <RefreshCw size={13} /> {lyricsLoading ? 'Syncing…' : 'Find Lyrics'}
              </button>
              <button
                className="btn-accent sm-btn"
                onClick={() => void resyncLyricsToVocals('align')}
                disabled={!jobId || lyricsLoading}
                title="Forced-align official lyrics directly to this track's isolated vocal stem (fixes live concerts & MV intros)"
              >
                <Wand2 size={13} /> Sync to Vocals
              </button>
              <button
                className="btn-ghost sm-btn"
                onClick={() => void resyncLyricsToVocals('whisper_only')}
                disabled={!jobId || lyricsLoading}
                title="Transcribe lyrics word-for-word straight from the singer's voice (best for live worship medleys & covers)"
              >
                <Sparkles size={13} /> Voice Only
              </button>
              <button
                className="btn-ghost sm-btn"
                onClick={() => { onTakeManualLyricsControl?.(); setEditingLyrics(v => !v) }}
                disabled={!jobId}
              >
                <Edit3 size={13} /> {editingLyrics ? 'Back to Karaoke' : 'Paste / Edit'}
              </button>
            </div>

            {!editingLyrics && jobId && (lyricLines.length > 0 || autoSyncState?.active) && (
              <div className="lyrics-sync-bar">
                <div className="sync-status-pills">
                  {autoSyncState?.active ? (
                    <span className="sync-badge syncing">
                      🔄 Auto-Syncing to Vocals (Attempt {autoSyncState.attempt}/{autoSyncState.maxAttempts}) — {autoSyncState.detail}
                      <button
                        className="manual-stop-btn"
                        onClick={() => onTakeManualLyricsControl?.()}
                        title="Stop automatic retry and switch to manual control"
                      >
                        Manual / Stop
                      </button>
                    </span>
                  ) : lyrics?.vocal_synced ? (
                    <span className="sync-badge good">
                      {lyrics.mms_refined ? '⚡ RTX Neural Phoneme-Locked (20ms)' : '✨ Vocal-Stem Locked'}
                      {typeof lyrics.sync_confidence === 'number'
                        ? ` · ${Math.round(lyrics.sync_confidence * 100)}% voice-anchored`
                        : ''}
                    </span>
                  ) : (
                    <span className="sync-badge warn">
                      ⏱ Standard Timing — click <b>Sync to Vocals</b> to lock onto this voice
                    </span>
                  )}
                </div>
                <div className="sync-offset-controls" title="Fine-tune lyric timing relative to vocals (+ makes lyrics appear earlier)">
                  <span>Fine-Tune:</span>
                  <button onClick={() => void nudgeSyncOffset(-0.5)}>−0.5s</button>
                  <button onClick={() => void nudgeSyncOffset(-0.1)}>−0.1s</button>
                  <button
                    className={'offset-readout ' + (syncOffset !== 0 ? 'shifted' : '')}
                    onClick={() => void nudgeSyncOffset(0, true)}
                    title="Click to reset offset to 0.0s"
                  >
                    {syncOffset > 0 ? `+${syncOffset.toFixed(1)}s` : `${syncOffset.toFixed(1)}s`}
                  </button>
                  <button onClick={() => void nudgeSyncOffset(0.1)}>+0.1s</button>
                  <button onClick={() => void nudgeSyncOffset(0.5)}>+0.5s</button>
                </div>
              </div>
            )}

            {editingLyrics ? (
              <div className="drum-kit-stage" style={{ flex: 1 }}>
                <div className="stage-label">PASTE LRC ([00:15.00] LINE) OR PLAIN LYRICS</div>
                <textarea
                  className="lyrics-editor"
                  value={customLyricsText}
                  onChange={e => setCustomLyricsText(e.target.value)}
                  placeholder="[00:12.50] First line of lyrics...&#10;Or paste plain lyrics — we'll automatically sync every word to the isolated vocal stem!"
                />
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 8, gap: 10 }}>
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#cfd5e4', cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={alignOnSave}
                      onChange={e => setAlignOnSave(e.target.checked)}
                    />
                    Auto-sync pasted lyrics to isolated vocal stem (recommended)
                  </label>
                  <button className="btn-accent sm-btn" onClick={() => void saveCustomLyrics()} disabled={lyricsLoading}>
                    <Save size={13} /> {lyricsLoading ? 'Syncing…' : 'Save & Sync Lyrics'}
                  </button>
                </div>
              </div>
            ) : (
              <div className="drum-kit-stage lyrics-stage" style={{ flex: 1 }}>
                <div className="stage-label">
                  LIVE CHORDS-OVER-LYRICS SHEET · KEY: {harmonyAnalysis.key}
                  {transpose !== 0 ? ` (${transpose > 0 ? '+' : ''}${transpose} ST)` : ''}
                  {lyrics?.synced ? ' · TIME-SYNCED' : lyrics?.lines?.length ? ' · AUTO-TIMED' : ''}
                  {lyrics?.source ? ` · ${lyrics.source}` : ''}
                </div>
                <div className="lyrics-scroll">
                  {!jobId && (
                    <div className="lyrics-empty">Load a separated song from Recent Sessions — lyrics & chords auto-load and lock onto the vocals automatically!</div>
                  )}
                  {jobId && isFetchingLyrics && (
                    <div className="lyrics-empty">
                      {lyricsSyncStatus || 'Auto-fetching & locking lyrics to isolated vocal stem (Whisper Large V3 + LRCLIB)…'}
                    </div>
                  )}
                  {jobId && !isFetchingLyrics && lyricLines.length === 0 && (
                    <div className="lyrics-empty">
                      No lyrics found automatically for &ldquo;{lyricsQuery || trackName}&rdquo;. Click <b>Voice Only</b> to transcribe straight from the singer&apos;s voice, or <b>Paste / Edit</b>!
                    </div>
                  )}
                  {lyricLines.map((ln, idx) => {
                    const nextTs = idx + 1 < lyricLines.length ? lyricLines[idx + 1].time : ln.time + 5
                    const lineEnd = ln.end && ln.end > ln.time + 0.3 ? Math.min(ln.end, nextTs) : Math.min(ln.time + 4.5, nextTs)
                    // Account for syncOffset when mapping chords onto this sung lyric window
                    const audioStart = Math.max(0, ln.time - syncOffset)
                    const audioEnd = Math.max(audioStart + 0.4, lineEnd - syncOffset)
                    const lineChords = findChordsInRange(harmonyAnalysis.segments, audioStart, audioEnd)
                    const isActiveLine = idx === activeLyricIndex
                    const isPastLine = idx < activeLyricIndex

                    return (
                      <button
                        key={`${ln.time}-${idx}`}
                        ref={isActiveLine ? activeLyricRef : null}
                        className={'lyric-line lyric-with-chords ' + (isActiveLine ? 'active' : isPastLine ? 'past' : '')}
                        onClick={() => { if (ready) onSeek(Math.max(0, ln.time - syncOffset)) }}
                      >
                        <span className="lyric-ts">{timecode(Math.max(0, ln.time - syncOffset))}</span>
                        <div className="lyric-body">
                          {lineChords.length > 0 && (
                            <div className="lyric-chords-row">
                              {lineChords.map((c, ci) => (
                                <span
                                  key={`${c.chord}-${ci}`}
                                  className={'lyric-chord-badge ' + (isActiveLine && liveTime >= c.start && liveTime <= c.end ? 'now' : '')}
                                >
                                  {c.chord}
                                </span>
                              ))}
                            </div>
                          )}
                          <span className="lyric-txt">
                            {isActiveLine && ln.words && ln.words.length > 0 ? (
                              ln.words.map((w, wi) => {
                                const sung = lyricsClock >= w.start - 0.05
                                const singingNow = lyricsClock >= w.start - 0.05 && lyricsClock <= w.end + 0.14
                                return (
                                  <span
                                    key={`${wi}-${w.start}`}
                                    className={'karaoke-word ' + (singingNow ? 'now' : sung ? 'sung' : 'upcoming')}
                                  >
                                    {w.word}{' '}
                                  </span>
                                )
                              })
                            ) : (
                              ln.text
                            )}
                          </span>
                        </div>
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 5: ALL-IN-ONE FULL BAND STAGE */}
        {tab === 'all' && (
          <div className="viz-all-grid">
            <div className="drum-kit-stage">
              <div className="stage-label">LIVE FULL-BAND INSTRUMENT ACTIVITY</div>
              <div className="band-meters-list">
                {BAND_METERS.map(bm => (
                  <div key={bm.id} className="band-meter-row">
                    <span>{bm.label}</span>
                    <div className="drum-meter-track" style={{ flex: 1, height: 8 }}>
                      <div className="drum-meter-fill" ref={el => { bandBarRefs.current[bm.id] = el }} style={{ background: bm.color }} />
                    </div>
                  </div>
                ))}
              </div>
              <div className="stage-label" style={{ marginTop: 12 }}>LIVE LYRIC LINE</div>
              <div className="mini-lyric-box">
                <strong>{currentLyric || (jobId ? 'Open Synced Lyrics tab to search or paste lyrics' : 'Load a song for synced lyrics')}</strong>
                {nextLyric && <small>{nextLyric}</small>}
              </div>
            </div>

            <div className="drum-kit-stage">
              <div className="stage-label">LIVE CHORD ({currentChord?.chord || '—'} → {nextChord?.chord || '—'}) · PIANO & GUITAR</div>
              <PianoKeyboardSVG chord={currentChord} compact />
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-around', marginTop: 10, gap: 10 }}>
                <div style={{ width: 175 }}><GuitarFretboardSVG chord={currentChord} compact /></div>
                <div style={{ textAlign: 'center' }}>
                  <div className="chord-big">{currentChord?.chord || '—'}</div>
                  <div style={{ fontSize: 12, color: '#9ca4b8', marginTop: 4 }}>
                    Key: <b style={{ color: '#e8ecf6' }}>{harmonyAnalysis.key}</b>
                  </div>
                  <div style={{ fontSize: 12, color: '#9ca4b8', marginTop: 2 }}>
                    Bass Root: <b style={{ color: '#2dd4bf' }}>{bassRoot ? `${bassRoot.stringName} fret ${bassRoot.fret}` : '—'}</b>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
