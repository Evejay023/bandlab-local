import { Layers3, Music, Play, Sparkles, X, Zap } from 'lucide-react'
import type { Model } from '../api'

export type PendingImport =
  | { kind: 'file'; file: File; name: string }
  | { kind: 'local'; path: string; name: string }

const MODEL_CARDS: {
  id: Model
  title: string
  badge: string
  desc: string
  stems: string
}[] = [
  {
    id: 'studio_ultra',
    title: 'Ultra Deep',
    badge: '14 Stems · Full Breakdown',
    desc: 'Lead + Backing + Vocal FX, Kick/Snare/Hi-Hat/Toms/Ride/Crash, Bass, Guitar, Piano, Wind/Brass & Synth.',
    stems: '~1.5–2.5 min per song on RTX 4050',
  },
  {
    id: 'studio_pro',
    title: 'Pro 7-Stem',
    badge: 'Recommended · Best Balance',
    desc: 'BS-RoFormer 6-Stem + Mel-Band De-Reverb: Dry Vocals, Vocal FX, Drums, Bass, Guitar, Accurate Piano & Other.',
    stems: '~40–60 sec per song on RTX 4050',
  },
  {
    id: 'htdemucs_6s',
    title: '6-Stem Fast',
    badge: 'Fast · Demucs v4',
    desc: 'Quick 6-instrument separation (Vocals, Drums, Bass, Guitar, Piano, Other) for fast rehearsals.',
    stems: '~20–30 sec per song on RTX 4050',
  },
  {
    id: 'htdemucs',
    title: '4-Stem',
    badge: 'Fastest · Cleanest 4-Split',
    desc: 'Classic 4-stem split (Vocals, Drums, Bass, Other) with minimal bleed.',
    stems: '~12–18 sec per song on RTX 4050',
  },
]

export function ImportModelModal({
  pending,
  model,
  onSelectModel,
  onRemoveItem,
  onConfirm,
  onCancel,
  submitting,
}: {
  pending: PendingImport[]
  model: Model
  onSelectModel: (m: Model) => void
  onRemoveItem: (index: number) => void
  onConfirm: () => void
  onCancel: () => void
  submitting: boolean
}) {
  const isBulk = pending.length > 1
  return (
    <div className="modal-backdrop" onClick={() => { if (!submitting) onCancel() }}>
      <div className="modal-card import-modal" role="dialog" aria-label="Choose Separation Model" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-title">
            <Layers3 size={18} />
            <div>
              <strong>{isBulk ? `Bulk Separation (${pending.length} tracks)` : 'Choose Separation Model'}</strong>
              <small>
                {isBulk
                  ? 'All selected tracks will queue and process sequentially on GPU'
                  : 'Select how deeply to split this track before processing'}
              </small>
            </div>
          </div>
          <button className="icon-close" onClick={onCancel} disabled={submitting} aria-label="Cancel">
            <X size={16} />
          </button>
        </div>

        <div className="pending-track-list">
          {pending.map((item, idx) => (
            <div className="pending-track-pill" key={`${item.name}-${idx}`}>
              <Music size={14} />
              <span title={item.name}>{item.name}</span>
              {isBulk && (
                <button
                  type="button"
                  className="pending-remove"
                  disabled={submitting}
                  onClick={() => onRemoveItem(idx)}
                  aria-label={'Remove ' + item.name}
                >
                  <X size={12} />
                </button>
              )}
            </div>
          ))}
        </div>

        <div className="model-cards">
          {MODEL_CARDS.map(card => {
            const active = model === card.id
            return (
              <button
                key={card.id}
                type="button"
                disabled={submitting}
                className={'model-card ' + (active ? 'active' : '')}
                onClick={() => onSelectModel(card.id)}
              >
                <div className="model-card-top">
                  <strong>
                    {card.id === 'studio_ultra' || card.id === 'studio_pro' ? <Sparkles size={13} /> : <Zap size={13} />}
                    {card.title}
                  </strong>
                  <span className="model-card-badge">{card.badge}</span>
                </div>
                <p>{card.desc}</p>
                <small>{card.stems}</small>
              </button>
            )
          })}
        </div>

        <div className="modal-footer">
          <button type="button" className="help-button" onClick={onCancel} disabled={submitting}>
            Cancel
          </button>
          <button type="button" className="button primary" onClick={onConfirm} disabled={submitting || pending.length === 0}>
            <Play size={14} fill="currentColor" />
            {submitting
              ? 'Queuing…'
              : isBulk
                ? `Start Bulk Separation (${pending.length})`
                : 'Start Separation'}
          </button>
        </div>
      </div>
    </div>
  )
}
