export type InstrumentCategory =
  | 'Keyboards'
  | 'Drums'
  | 'Bass'
  | 'Guitar'
  | 'Strings'
  | 'Brass'
  | 'Woodwinds'
  | 'Synths'
  | 'Mallet & World'

export type InstrumentKind = 'soundfont' | 'drum' | 'synth'

export interface InstrumentDef {
  id: string
  name: string
  category: InstrumentCategory
  kind: InstrumentKind
  /** smplr Soundfont instrument name, DrumMachine kit name, or Tone synth preset */
  smplrName: string
  color: string
  defaultOctave: number
}

export type DrumLaneId =
  | 'kick'
  | 'snare'
  | 'clap'
  | 'hihat-closed'
  | 'hihat-open'
  | 'tom'
  | 'rim'
  | 'crash'

export interface DrumLaneDef {
  id: DrumLaneId
  label: string
  short: string
  color: string
  /** Candidate smplr drum sample names in priority order */
  sampleAliases: string[]
}

export interface PianoNote {
  id: string
  /** Scientific pitch notation, e.g. "C4", "F#3" */
  note: string
  /** 16th-note step index (0..63 for 4 bars) */
  step: number
  /** Length in 16th-note steps (1..16) */
  durationSteps: number
  /** Velocity 0.1..1.0 */
  velocity: number
}

export type DrumPattern = Record<DrumLaneId, boolean[]>

export interface TrackFX {
  eqLow: number       // -18 to +12 dB
  eqMid: number       // -18 to +12 dB
  eqHigh: number      // -18 to +12 dB
  filterFreq: number  // 120 to 18000 Hz (lowpass)
  filterQ: number     // 0.5 to 12
  distortion: number  // 0 to 1 (wet/drive)
  chorus: number      // 0 to 1 (wet)
  delayWet: number    // 0 to 1
  delayTime: '16n' | '8n' | '8n.' | '4n'
  delayFeedback: number // 0 to 0.85
  reverbWet: number   // 0 to 1
  reverbDecay: number // 0.4 to 6.0 sec
  compThreshold: number // -48 to 0 dB
  bypass: boolean
}

export interface MasterFX {
  volume: number      // 0 to 1.5
  eqLow: number       // -12 to +12 dB
  eqMid: number       // -12 to +12 dB
  eqHigh: number      // -12 to +12 dB
  reverbWet: number   // 0 to 0.8
  compThreshold: number // -36 to 0 dB
  limiterDb: number   // -12 to -0.5 dB
}

export interface WorkshopTrack {
  id: string
  name: string
  instrumentId: string
  color: string
  volume: number // 0..1.5
  pan: number    // -1..1
  muted: boolean
  solo: boolean
  notes: PianoNote[]
  drumPattern: DrumPattern
  fx: TrackFX
}

export interface WorkshopProject {
  id: string
  name: string
  bpm: number
  bars: number
  tracks: WorkshopTrack[]
  masterFx: MasterFX
}
