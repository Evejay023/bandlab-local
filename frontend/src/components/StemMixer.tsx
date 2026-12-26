import { useState } from 'react'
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
        {controls.map(c => {
          const info = stemInfo[c.name]
          const Icon = icons[c.name]
          return (
            <div className="channel" key={c.name} style={{ '--stem': info.color } as React.CSSProperties}>
              <div className="channel-top">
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
