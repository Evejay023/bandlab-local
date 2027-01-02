import type { StemName, StemSource } from './audio/StemAudioEngine'
export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
export const LOCAL_DRAG_MIME = 'application/x-bandlab-local-path'

export type Model = 'studio_ultra' | 'studio_pro' | 'htdemucs_6s' | 'htdemucs'
export type Job = {
  job_id: string
  status: 'queued' | 'extracting' | 'separating' | 'done' | 'error'
  progress: number
  stage: string
  filename: string
  model: Model
  duration?: number
  created_at?: number
  stems?: StemSource[]
  error?: string | null
}

export type LocalTrackItem = {
  name: string
  path: string
  ext: string
  size_bytes: number
  modified: number
}

export type LibraryFolder = {
  id: string
  name: string
  path: string
  exists: boolean
  files: LocalTrackItem[]
}

export type LibraryResponse = {
  folders: LibraryFolder[]
}

export type UiThemeId = 'violet' | 'cyan' | 'emerald' | 'rose' | 'amber'
export type MixerLayoutMode = 'auto' | 'right' | 'bottom'
export type DensityMode = 'comfortable' | 'compact'

export type UiPrefs = {
  theme: UiThemeId
  mixerLayout: MixerLayoutMode
  density: DensityMode
}

export const UI_THEMES: Record<UiThemeId, {
  label: string
  accent: string
  soft: string
  border: string
  text: string
  ink: string
}> = {
  violet: { label: 'Violet Studio', accent: '#a98bff', soft: '#292337', border: '#544175', text: '#cfbcff', ink: '#191224' },
  cyan: { label: 'Cyber Cyan', accent: '#38bdf8', soft: '#172a38', border: '#275b7a', text: '#bae6fd', ink: '#091a26' },
  emerald: { label: 'Emerald Mix', accent: '#34d399', soft: '#162d26', border: '#26614e', text: '#a7f3d0', ink: '#071f17' },
  rose: { label: 'Rose Neon', accent: '#f472b6', soft: '#331d2a', border: '#6e3455', text: '#fbcfe8', ink: '#240b18' },
  amber: { label: 'Amber Gold', accent: '#fbbf24', soft: '#322918', border: '#6e5422', text: '#fde68a', ink: '#241a06' },
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(API_URL + path, options)
  if (!res.ok) {
    let detail = ''
    try { const body = await res.json(); detail = typeof body.detail === 'string' ? body.detail : '' } catch { /* non-JSON */ }
    throw new Error(detail || 'Request failed (' + res.status + ')')
  }
  return res.json() as Promise<T>
}

export const stemInfo: Record<StemName, { label: string; color: string }> = {
  vocals: { label: 'Lead Vocals', color: '#b49aff' },
  backing_vocals: { label: 'Backing Vocals', color: '#c084fc' },
  vocal_fx: { label: 'Vocal FX', color: '#e879f9' },
  drums: { label: 'Drums', color: '#f6a66a' },
  kick: { label: 'Kick', color: '#f97316' },
  snare: { label: 'Snare', color: '#fb7185' },
  hihat: { label: 'Hi-Hat', color: '#facc15' },
  toms: { label: 'Toms', color: '#fb923c' },
  ride: { label: 'Ride', color: '#fde047' },
  crash: { label: 'Crash', color: '#fdba74' },
  bass: { label: 'Bass', color: '#56c9b3' },
  guitar: { label: 'Guitar', color: '#ed83a7' },
  piano: { label: 'Piano', color: '#78adf5' },
  wind_brass: { label: 'Wind / Brass', color: '#a3e635' },
  other: { label: 'Synth / Other', color: '#b8c17b' },
}

export function timecode(t: number) {
  const n = Math.max(0, Math.floor(t || 0))
  return Math.floor(n / 60).toString().padStart(2, '0') + ':' + (n % 60).toString().padStart(2, '0')
}
