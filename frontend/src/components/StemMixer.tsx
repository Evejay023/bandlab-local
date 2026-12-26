import { useEffect, useRef, useState } from 'react'
import {
  Mic2,
  Users,
  Sparkles,
  Drum,
  CircleDot,
  Disc,
  AudioLines,
  Guitar,
  Piano,
  Wind,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { stemInfo } from '../api'
import type { StemControl, StemName } from '../audio/StemAudioEngine'

const icons: Record<StemName, typeof Mic2> = {
  vocals: Mic2,
  backing_vocals: Users,
  vocal_fx: Sparkles,
  drums: Drum,
  kick: CircleDot,
  snare: Drum,
  hihat: Disc,
  toms: Drum,
  ride: Disc,
  crash: Disc,
  bass: AudioLines,
  guitar: Guitar,
  piano: Piano,
  wind_brass: Wind,
  other: SlidersHorizontal,
}

export const STEM_SHORTCUT_KEYS = [
  '1', '2', '3', '4', '5',
  'Q', 'W', 'E', 'R', 'T',
  'A', 'S', 'D', 'F',
  'Z', 'X', 'C', 'V',
] as const

export const allNames: StemName[] = ['vocals', 'vocal_fx', 'drums', 'bass', 'guitar', 'piano', 'other']

export const PRESET_GROUPS = [
  {
    title: 'General',
    items: ['Full Mix', 'No Vocals (Instrumental)', 'All Vocals (Acapella)'],
  },
  {
    title: 'Vocals Section',
    items: ['Lead Only (Dry)', 'Backing Only', 'Vocal FX Only', 'Lead + Backing (No FX)', 'No Lead (Karaoke)'],
  },
  {
    title: 'Drums & Rhythm',
    items: ['Drums + Bass Only', 'Drums Only', 'No Drums', 'Kick + Snare Only', 'Kick + Bass Groove', 'No Kick', 'No Snare'],
  },
  {
    title: 'Instruments',
    items: [
      'Guitar Only',
      'No Guitar',
      'Piano Only',
      'No Piano',
      'Bass Only',
      'No Bass',
      'Wind / Brass Only',
      'Synth / Other Only',
      'No Synth / Other',
    ],
  },
] as const

export type Preset = (typeof PRESET_GROUPS)[number]['items'][number]

export function StemMixer({
  controls,
  onChange,
  preset,
  onPreset,
}: {
  controls: StemControl[]
  onChange: (c: StemControl[]) => void
  preset: Preset | null
  onPreset: (p: Preset) => void
}) {
  const [presetsOpen, setPresetsOpen] = useState(false)
  const [heldIndices, setHeldIndices] = useState<number[]>([])

  const controlsRef = useRef(controls)
  controlsRef.current = controls
  const onChangeRef = useRef(onChange)
  onChangeRef.current = onChange
  const heldSetRef = useRef<Set<number>>(new Set())
  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({})

  useEffect(() => {
    const keyToIndex = new Map<string, number>()
    STEM_SHORTCUT_KEYS.forEach((k, idx) => keyToIndex.set(k.toLowerCase(), idx))

    const syncHeld = () => setHeldIndices(Array.from(heldSetRef.current))

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const target = e.target as HTMLElement | null
      if (target?.closest('input, select, textarea, [contenteditable]')) return

      const k = e.key.toLowerCase()

      // While holding any stem key(s), pressing M or S toggles Mute/Solo on held stems
      if (heldSetRef.current.size > 0 && (k === 'm' || k === 's')) {
        if (e.repeat) return
        e.preventDefault()
        const held = heldSetRef.current
        const next = controlsRef.current.map((c, idx) => {
          if (!held.has(idx)) return c
          return k === 'm' ? { ...c, muted: !c.muted } : { ...c, solo: !c.solo }
        })
        onChangeRef.current(next)
        return
      }

      const idx = keyToIndex.get(k)
      if (idx === undefined || idx >= controlsRef.current.length) return
      if (!heldSetRef.current.has(idx)) {
        heldSetRef.current.add(idx)
        syncHeld()
        // Focus the topmost (lowest index) held stem so multi-hold always anchors to the highest one
        const topIdx = Math.min(...heldSetRef.current)
        const topStem = controlsRef.current[topIdx]?.name
        if (topStem) {
          cardRefs.current[topStem]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
        }
      }
    }

    const onKeyUp = (e: KeyboardEvent) => {
      const idx = keyToIndex.get(e.key.toLowerCase())
      if (idx !== undefined && heldSetRef.current.delete(idx)) {
        syncHeld()
      }
    }

    const onBlur = () => {
      if (heldSetRef.current.size > 0) {
        heldSetRef.current.clear()
        syncHeld()
      }
    }

    const onWheel = (e: WheelEvent) => {
      if (heldSetRef.current.size === 0) return
      e.preventDefault()
      const delta = e.deltaY < 0 ? 0.05 : -0.05
      const held = heldSetRef.current
      const next = controlsRef.current.map((c, idx) => {
        if (!held.has(idx)) return c
        const vol = Math.max(0, Math.min(2, Math.round((c.volume + delta) * 100) / 100))
        return { ...c, volume: vol, muted: vol > 0 ? false : c.muted }
      })
      onChangeRef.current(next)
    }

    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    window.addEventListener('blur', onBlur)
    window.addEventListener('wheel', onWheel, { passive: false })
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('keyup', onKeyUp)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('wheel', onWheel)
    }
  }, [])

  function update(name: StemName, patch: Partial<StemControl>) {
    onChange(controls.map(c => (c.name === name ? { ...c, ...patch } : c)))
  }

  return (
    <section className="panel mixer-panel">
      <div className="section-heading">
        <div>
          <div className="eyebrow">03 / MIXER</div>
          <h2>Stem mixer</h2>
        </div>
        <button
          type="button"
          className="mixer-presets-trigger"
          onClick={() => setPresetsOpen(true)}
          title="Open Practice Filter Presets"
        >
          <span>{preset || 'Custom'}</span>
          <SlidersHorizontal size={15} />
        </button>
      </div>

      <div className="channels">
        {controls.map((c, idx) => {
          const info = stemInfo[c.name]
          const Icon = icons[c.name]
          const keyLabel = STEM_SHORTCUT_KEYS[idx]
          const isHeld = heldIndices.includes(idx)
          return (
            <div
              ref={el => { cardRefs.current[c.name] = el }}
              className={'channel ' + (isHeld ? 'key-held' : '')}
              key={c.name}
              style={{ '--stem': info.color } as React.CSSProperties}
            >
              <div className="channel-top">
                {keyLabel && (
                  <kbd
                    className={'stem-key ' + (isHeld ? 'active' : '')}
                    title={`Hold [${keyLabel}] + Scroll mouse wheel to adjust ${info.label} volume (press M/S while held to Mute/Solo)`}
                  >
                    {keyLabel}
                  </kbd>
                )}
                <span className="stem-icon"><Icon size={15} /></span>
                <strong>{info.label}</strong>
              </div>
              <div className="channel-controls">
                <button
                  className={c.muted ? 'on mute' : ''}
                  aria-label={'Mute ' + info.label}
                  aria-pressed={c.muted}
                  onClick={() => update(c.name, { muted: !c.muted })}
                >
                  M
                </button>
                <button
                  className={c.solo ? 'on solo' : ''}
                  aria-label={'Solo ' + info.label}
                  aria-pressed={c.solo}
                  onClick={() => update(c.name, { solo: !c.solo })}
                >
                  S
                </button>
                <span>{Math.round(c.volume * 100)}%</span>
              </div>
              <input
                aria-label={info.label + ' volume'}
                type="range"
                min="0"
                max="2"
                step="0.01"
                value={c.volume}
                style={{ '--fill': c.volume * 50 + '%' } as React.CSSProperties}
                onChange={e => update(c.name, Number.isFinite(+e.target.value) ? { volume: +e.target.value } : {})}
              />
            </div>
          )
        })}
      </div>

      {heldIndices.length > 0 && (
        <div className="adjust-hud" role="status" aria-live="polite">
          <div className="adjust-hud-head">
            <span className="adjust-dot" />
            <strong>
              {heldIndices.length === 1
                ? `${stemInfo[controls[heldIndices[0]].name].label} is adjusting`
                : `Adjusting ${heldIndices.length} stems`}
            </strong>
            <small>Scroll wheel · M / S</small>
          </div>
          <div className="adjust-hud-list">
            {[...heldIndices]
              .sort((a, b) => a - b)
              .map(idx => {
                const c = controls[idx]
                if (!c) return null
                const info = stemInfo[c.name]
                const keyLabel = STEM_SHORTCUT_KEYS[idx]
                const pct = Math.round(c.volume * 100)
                return (
                  <div className="adjust-hud-row" key={c.name} style={{ '--stem': info.color } as React.CSSProperties}>
                    <kbd className="stem-key active">{keyLabel}</kbd>
                    <span className="adjust-hud-name">{info.label}</span>
                    <div className="adjust-hud-bar"><i style={{ width: Math.min(100, c.volume * 50) + '%' }} /></div>
                    <b className="adjust-hud-pct">{c.muted ? 'MUTE' : `${pct}%`}</b>
                  </div>
                )
              })}
          </div>
        </div>
      )}

      {presetsOpen && (
        <div className="modal-backdrop" onClick={() => setPresetsOpen(false)}>
          <div className="modal-card presets-modal" role="dialog" aria-label="Practice Filter Presets" onClick={e => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-title">
                <SlidersHorizontal size={18} />
                <div>
                  <strong>Stem Filter Presets</strong>
                  <small>1-click vocal, drum & instrument isolation</small>
                </div>
              </div>
              <button className="icon-close" onClick={() => setPresetsOpen(false)} aria-label="Close">
                <X size={16} />
              </button>
            </div>

            {PRESET_GROUPS.map(group => (
              <div className="modal-section" key={group.title}>
                <label className="modal-label">{group.title}</label>
                <div className="preset-modal-grid">
                  {group.items.map(item => (
                    <button
                      key={item}
                      type="button"
                      className={'preset-modal-btn ' + (preset === item ? 'active' : '')}
                      onClick={() => {
                        onPreset(item)
                        setPresetsOpen(false)
                      }}
                    >
                      {item}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
