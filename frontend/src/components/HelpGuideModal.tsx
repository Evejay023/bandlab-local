import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  CircleHelp,
  Compass,
  FolderOpen,
  Layers3,
  Palette,
  Play,
  SlidersHorizontal,
  Sparkles,
  Waves,
  X,
} from 'lucide-react'

export interface TourStep {
  id: string
  selector: string
  title: string
  description: string
  tip: string
  ensureSidebar?: boolean
}

export const TOUR_STEPS: TourStep[] = [
  {
    id: 'library',
    selector: '[data-tour="sidebar"]',
    title: '1. Auto-Scan Library & Recent Sessions',
    description:
      'Your Desktop\\Music and Downloads folders are scanned automatically here. Expand any section to click or drag songs straight into the studio, or reload previous sessions with their model badges.',
    tip: 'Tip: Press Ctrl + B anytime to hide the sidebar and dock the Stem Mixer to the right side.',
    ensureSidebar: true,
  },
  {
    id: 'import',
    selector: '[data-tour="import"]',
    title: '2. Drop Music & Choose AI Model',
    description:
      'Drop any MP4, MP3, WAV, M4A, or FLAC file here (or click Browse). A Hold & Pick modal will open so you can choose between Ultra Deep (14 Stems), Pro 7-Stem, 6-Stem Fast, or 4-Stem before processing.',
    tip: 'Tip: You can also drag and drop audio files anywhere on the screen.',
  },
  {
    id: 'waveform',
    selector: '[data-tour="waveform"]',
    title: '3. Multitrack Waveform & A–B Loop Trimmer',
    description:
      'See every separated instrument aligned on one timeline. Click anywhere to seek, and drag the left/right purple handles to set a precise trim or practice loop region.',
    tip: 'Tip: Press L to toggle gapless looping inside your selected trim region.',
  },
  {
    id: 'transport',
    selector: '[data-tour="transport"]',
    title: '4. Transport, Speed & Trim Export',
    description:
      'Control playback (Space), loop (L), slow down tricky solos (0.5× – 1.25×), and click Trim & Export Mix to download only your active stems within the trimmed region as MP3 or WAV.',
    tip: 'Tip: Switch between MP3 and WAV export formats in the bottom-right footer.',
  },
  {
    id: 'mixer',
    selector: '[data-tour="mixer"]',
    title: '5. Stem Mixer & 24 Practice Presets',
    description:
      'Mute (M), Solo (S), or balance volumes for every stem in real time with zero audio clicks. Click the Presets button at the top-right of the mixer to open 24 grouped presets (Lead Only, Backing, Kick+Snare, No Guitar, Piano Only, and more).',
    tip: 'Tip: Soloing any stem automatically mutes all non-soloed stems.',
  },
  {
    id: 'customize',
    selector: '[data-tour="header-actions"]',
    title: '6. Customize UI & Full Studio Suite',
    description:
      'Switch between 5 studio accent themes, choose Auto/Right/Bottom mixer docking, add custom auto-scan folders, or jump straight into Production Workshop (:5174) and Media Downloader (:5175).',
    tip: 'You are ready to practice! Click Finish to start.',
  },
]

const GUIDE_ITEMS = [
  {
    icon: FolderOpen,
    title: 'Auto-Scan Sidebar & Sessions',
    desc: 'Automatically scans Desktop\\Music and Downloads. Drag or click any track to separate, see model badges on Recent Sessions, or delete old sessions.',
  },
  {
    icon: Layers3,
    title: '4 AI Separation Modes (GPU)',
    desc: 'Ultra Deep (14 stems: Lead/Backing/FX, Kick/Snare/Hi-Hat/Toms/Ride/Crash, Bass/Guitar/Piano/Wind/Synth), Pro 7-Stem, 6-Stem Fast, and 4-Stem.',
  },
  {
    icon: Waves,
    title: 'Waveform Editor & A–B Loop',
    desc: 'Click anywhere on the waveform to scrub and drag the left/right handles to set a practice loop (L) or trim boundaries.',
  },
  {
    icon: SlidersHorizontal,
    title: 'Stem Mixer & 24 Filter Presets',
    desc: 'Instant click-free Mute (M), Solo (S), and Volume per stem, plus a clean Presets modal grouped into General, Vocals, Drums, and Instruments.',
  },
  {
    icon: Play,
    title: 'Practice Controls & Trim Export',
    desc: 'Space to Play/Pause, 0.5×–1.25× speed control, and 1-click FFmpeg Trim & Export Mix (MP3 or WAV) of only your active stems.',
  },
  {
    icon: Palette,
    title: 'Customize UI, Workshop & Downloader',
    desc: 'Pick from 5 accent themes, hide sidebar (Ctrl+B) to auto-dock the mixer right, produce beats in Workshop (:5174), or fetch tracks in Downloader (:5175).',
  },
]

export function HelpGuideModal({
  onExplore,
  onClose,
}: {
  onExplore: () => void
  onClose: () => void
}) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card help-modal" role="dialog" aria-label="Studio Guide & Help" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-title">
            <CircleHelp size={19} />
            <div>
              <strong>BandLab Local — Studio Guide</strong>
              <small>How every tool works + keyboard shortcuts</small>
            </div>
          </div>
          <button className="icon-close" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>

        <div className="guide-grid">
          {GUIDE_ITEMS.map(item => {
            const Icon = item.icon
            return (
              <div className="guide-card" key={item.title}>
                <div className="guide-icon"><Icon size={16} /></div>
                <div>
                  <strong>{item.title}</strong>
                  <p>{item.desc}</p>
                </div>
              </div>
            )
          })}
        </div>

        <div className="shortcuts-bar">
          <span><kbd>Space</kbd> Play / Pause</span>
          <span><kbd>L</kbd> Loop</span>
          <span><kbd>Ctrl</kbd>+<kbd>B</kbd> Sidebar</span>
          <span><kbd>1–5</kbd> <kbd>Q–T</kbd> <kbd>A–F</kbd> <kbd>Z–V</kbd> Hold + Scroll = Live Volume</span>
        </div>

        <div className="modal-footer">
          <button type="button" className="help-button" onClick={onClose}>
            Close
          </button>
          <button type="button" className="button primary" onClick={onExplore}>
            <Compass size={15} /> Explore Interactive Tour
          </button>
        </div>
      </div>
    </div>
  )
}

export function GuidedTourOverlay({
  stepIndex,
  onStepChange,
  onFinish,
}: {
  stepIndex: number
  onStepChange: (next: number) => void
  onFinish: () => void
}) {
  const step = TOUR_STEPS[stepIndex]
  const [rect, setRect] = useState<DOMRect | null>(null)

  useEffect(() => {
    if (!step) return
    const update = () => {
      const el = document.querySelector(step.selector)
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' })
        setRect(el.getBoundingClientRect())
      } else {
        setRect(null)
      }
    }
    const timer = window.setTimeout(update, 120)
    window.addEventListener('resize', update)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('resize', update)
    }
  }, [step])

  if (!step) return null

  const isFirst = stepIndex === 0
  const isLast = stepIndex === TOUR_STEPS.length - 1

  // Position tooltip smartly below or above the highlighted element
  const tooltipStyle: React.CSSProperties = rect
    ? (() => {
        const vw = window.innerWidth
        const vh = window.innerHeight
        const cardW = 360
        const preferBelow = rect.bottom + 210 < vh
        const top = preferBelow
          ? Math.min(vh - 210, rect.bottom + 12)
          : Math.max(16, rect.top - 205)
        const left = Math.max(16, Math.min(vw - cardW - 16, rect.left + rect.width / 2 - cardW / 2))
        return { top, left, width: cardW }
      })()
    : { top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 360 }

  return (
    <div className="tour-layer" role="dialog" aria-label="Interactive Studio Tour">
      <div className="tour-dim" onClick={onFinish} />
      {rect && (
        <div
          className="tour-spotlight"
          style={{
            top: Math.max(4, rect.top - 4),
            left: Math.max(4, rect.left - 4),
            width: rect.width + 8,
            height: rect.height + 8,
          }}
        />
      )}
      <div className="tour-card" style={tooltipStyle}>
        <div className="tour-head">
          <span className="tour-step-pill">
            <Sparkles size={12} /> Step {stepIndex + 1} of {TOUR_STEPS.length}
          </span>
          <button className="icon-close" onClick={onFinish} aria-label="Close tour"><X size={14} /></button>
        </div>
        <h3>{step.title}</h3>
        <p>{step.description}</p>
        <div className="tour-tip">{step.tip}</div>
        <div className="tour-actions">
          <button className="help-button" onClick={onFinish}>Close</button>
          <div className="tour-nav-btns">
            {!isFirst && (
              <button className="help-button" onClick={() => onStepChange(stepIndex - 1)}>
                <ArrowLeft size={14} /> Back
              </button>
            )}
            <button
              className="button primary"
              onClick={() => (isLast ? onFinish() : onStepChange(stepIndex + 1))}
            >
              {isLast ? 'Finish' : 'Next'} {!isLast && <ArrowRight size={14} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
