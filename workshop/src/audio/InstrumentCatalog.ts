import type { DrumLaneDef, InstrumentCategory, InstrumentDef } from './types'

export const INSTRUMENT_CATEGORIES: InstrumentCategory[] = [
  'Keyboards',
  'Drums',
  'Bass',
  'Guitar',
  'Strings',
  'Brass',
  'Woodwinds',
  'Synths',
  'Mallet & World',
]

export const DRUM_LANES: DrumLaneDef[] = [
  { id: 'kick', label: 'Kick', short: 'BD', color: '#f97316', sampleAliases: ['kick', 'bd', 'bassdrum'] },
  { id: 'snare', label: 'Snare', short: 'SD', color: '#fb7185', sampleAliases: ['snare', 'sd'] },
  { id: 'clap', label: 'Clap', short: 'CP', color: '#f472b6', sampleAliases: ['clap', 'cp', 'handclap'] },
  { id: 'hihat-closed', label: 'Closed Hat', short: 'CH', color: '#facc15', sampleAliases: ['hihat-close', 'hihat', 'ch', 'closed_hihat'] },
  { id: 'hihat-open', label: 'Open Hat', short: 'OH', color: '#fde047', sampleAliases: ['hihat-open', 'oh', 'open_hihat'] },
  { id: 'tom', label: 'Tom', short: 'TM', color: '#38bdf8', sampleAliases: ['tom-mid', 'tom-low', 'tom', 'mt'] },
  { id: 'rim', label: 'Rim / Perc', short: 'RM', color: '#a78bfa', sampleAliases: ['rimshot', 'rim', 'cowbell', 'clave'] },
  { id: 'crash', label: 'Crash / Cymbal', short: 'CR', color: '#34d399', sampleAliases: ['cymbal', 'crash', 'ride'] },
]

export const INSTRUMENTS: InstrumentDef[] = [
  // KEYBOARDS
  { id: 'acoustic_grand_piano', name: 'Acoustic Grand Piano', category: 'Keyboards', kind: 'soundfont', smplrName: 'acoustic_grand_piano', color: '#78adf5', defaultOctave: 4 },
  { id: 'bright_acoustic_piano', name: 'Bright Studio Piano', category: 'Keyboards', kind: 'soundfont', smplrName: 'bright_acoustic_piano', color: '#60a5fa', defaultOctave: 4 },
  { id: 'electric_piano_1', name: 'Rhodes Electric Piano', category: 'Keyboards', kind: 'soundfont', smplrName: 'electric_piano_1', color: '#818cf8', defaultOctave: 4 },
  { id: 'electric_piano_2', name: 'FM Electric Piano', category: 'Keyboards', kind: 'soundfont', smplrName: 'electric_piano_2', color: '#a5b4fc', defaultOctave: 4 },
  { id: 'clavinet', name: 'Funk Clavinet', category: 'Keyboards', kind: 'soundfont', smplrName: 'clavinet', color: '#93c5fd', defaultOctave: 4 },
  { id: 'harpsichord', name: 'Harpsichord', category: 'Keyboards', kind: 'soundfont', smplrName: 'harpsichord', color: '#67e8f9', defaultOctave: 4 },
  { id: 'drawbar_organ', name: 'Hammond Drawbar Organ', category: 'Keyboards', kind: 'soundfont', smplrName: 'drawbar_organ', color: '#38bdf8', defaultOctave: 4 },
  { id: 'rock_organ', name: 'Rock Organ', category: 'Keyboards', kind: 'soundfont', smplrName: 'rock_organ', color: '#0ea5e9', defaultOctave: 4 },
  { id: 'church_organ', name: 'Church Pipe Organ', category: 'Keyboards', kind: 'soundfont', smplrName: 'church_organ', color: '#7dd3fc', defaultOctave: 4 },
  { id: 'accordion', name: 'Accordion', category: 'Keyboards', kind: 'soundfont', smplrName: 'accordion', color: '#bae6fd', defaultOctave: 4 },

  // DRUMS & KITS
  { id: 'drum_tr808', name: 'TR-808 Drum Machine', category: 'Drums', kind: 'drum', smplrName: 'TR-808', color: '#f6a66a', defaultOctave: 3 },
  { id: 'drum_linndrum', name: 'LinnDrum Vintage Kit', category: 'Drums', kind: 'drum', smplrName: 'LM-2', color: '#fb923c', defaultOctave: 3 },
  { id: 'drum_cr78', name: 'CR-78 Analog Kit', category: 'Drums', kind: 'drum', smplrName: 'Roland CR-8000', color: '#fdba74', defaultOctave: 3 },
  { id: 'drum_acoustic', name: 'Studio Synth Drum Kit', category: 'Drums', kind: 'drum', smplrName: 'MFB-512', color: '#f97316', defaultOctave: 3 },

  // BASS
  { id: 'electric_bass_finger', name: 'Finger Electric Bass', category: 'Bass', kind: 'soundfont', smplrName: 'electric_bass_finger', color: '#56c9b3', defaultOctave: 2 },
  { id: 'electric_bass_pick', name: 'Picked Electric Bass', category: 'Bass', kind: 'soundfont', smplrName: 'electric_bass_pick', color: '#2dd4bf', defaultOctave: 2 },
  { id: 'acoustic_bass', name: 'Upright Acoustic Bass', category: 'Bass', kind: 'soundfont', smplrName: 'acoustic_bass', color: '#14b8a6', defaultOctave: 2 },
  { id: 'fretless_bass', name: 'Fretless Bass', category: 'Bass', kind: 'soundfont', smplrName: 'fretless_bass', color: '#34d399', defaultOctave: 2 },
  { id: 'slap_bass_1', name: 'Funk Slap Bass', category: 'Bass', kind: 'soundfont', smplrName: 'slap_bass_1', color: '#10b981', defaultOctave: 2 },
  { id: 'synth_bass_1', name: 'Analog Synth Bass', category: 'Bass', kind: 'soundfont', smplrName: 'synth_bass_1', color: '#059669', defaultOctave: 2 },
  { id: 'synth_bass_2', name: '808 Sub Synth Bass', category: 'Bass', kind: 'synth', smplrName: 'sub_bass', color: '#6ee7b7', defaultOctave: 2 },

  // GUITAR
  { id: 'acoustic_guitar_nylon', name: 'Nylon Acoustic Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'acoustic_guitar_nylon', color: '#ed83a7', defaultOctave: 3 },
  { id: 'acoustic_guitar_steel', name: 'Steel Acoustic Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'acoustic_guitar_steel', color: '#f472b6', defaultOctave: 3 },
  { id: 'electric_guitar_jazz', name: 'Jazz Hollowbody Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'electric_guitar_jazz', color: '#ec4899', defaultOctave: 3 },
  { id: 'electric_guitar_clean', name: 'Clean Electric Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'electric_guitar_clean', color: '#fb7185', defaultOctave: 3 },
  { id: 'electric_guitar_muted', name: 'Muted Funk Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'electric_guitar_muted', color: '#fda4af', defaultOctave: 3 },
  { id: 'overdriven_guitar', name: 'Overdriven Rock Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'overdriven_guitar', color: '#e11d48', defaultOctave: 3 },
  { id: 'distortion_guitar', name: 'Heavy Distortion Guitar', category: 'Guitar', kind: 'soundfont', smplrName: 'distortion_guitar', color: '#f43f5e', defaultOctave: 3 },

  // STRINGS & ORCHESTRA
  { id: 'string_ensemble_1', name: 'Orchestral Strings', category: 'Strings', kind: 'soundfont', smplrName: 'string_ensemble_1', color: '#c084fc', defaultOctave: 4 },
  { id: 'violin', name: 'Solo Violin', category: 'Strings', kind: 'soundfont', smplrName: 'violin', color: '#a855f7', defaultOctave: 4 },
  { id: 'viola', name: 'Solo Viola', category: 'Strings', kind: 'soundfont', smplrName: 'viola', color: '#9333ea', defaultOctave: 3 },
  { id: 'cello', name: 'Solo Cello', category: 'Strings', kind: 'soundfont', smplrName: 'cello', color: '#7e22ce', defaultOctave: 3 },
  { id: 'pizzicato_strings', name: 'Pizzicato Strings', category: 'Strings', kind: 'soundfont', smplrName: 'pizzicato_strings', color: '#d8b4fe', defaultOctave: 4 },
  { id: 'orchestral_harp', name: 'Orchestral Harp', category: 'Strings', kind: 'soundfont', smplrName: 'orchestral_harp', color: '#e9d5ff', defaultOctave: 4 },
  { id: 'choir_aahs', name: 'Studio Choir Aahs', category: 'Strings', kind: 'soundfont', smplrName: 'choir_aahs', color: '#b49aff', defaultOctave: 4 },

  // BRASS
  { id: 'trumpet', name: 'Solo Trumpet', category: 'Brass', kind: 'soundfont', smplrName: 'trumpet', color: '#fbbf24', defaultOctave: 4 },
  { id: 'trombone', name: 'Trombone', category: 'Brass', kind: 'soundfont', smplrName: 'trombone', color: '#f59e0b', defaultOctave: 3 },
  { id: 'french_horn', name: 'French Horn', category: 'Brass', kind: 'soundfont', smplrName: 'french_horn', color: '#d97706', defaultOctave: 3 },
  { id: 'brass_section', name: 'Brass Section', category: 'Brass', kind: 'soundfont', smplrName: 'brass_section', color: '#fcd34d', defaultOctave: 4 },
  { id: 'tuba', name: 'Tuba', category: 'Brass', kind: 'soundfont', smplrName: 'tuba', color: '#b45309', defaultOctave: 2 },

  // WOODWINDS
  { id: 'alto_sax', name: 'Alto Saxophone', category: 'Woodwinds', kind: 'soundfont', smplrName: 'alto_sax', color: '#a3e635', defaultOctave: 4 },
  { id: 'tenor_sax', name: 'Tenor Saxophone', category: 'Woodwinds', kind: 'soundfont', smplrName: 'tenor_sax', color: '#84cc16', defaultOctave: 3 },
  { id: 'flute', name: 'Concert Flute', category: 'Woodwinds', kind: 'soundfont', smplrName: 'flute', color: '#bef264', defaultOctave: 5 },
  { id: 'clarinet', name: 'Clarinet', category: 'Woodwinds', kind: 'soundfont', smplrName: 'clarinet', color: '#65a30d', defaultOctave: 4 },
  { id: 'oboe', name: 'Oboe', category: 'Woodwinds', kind: 'soundfont', smplrName: 'oboe', color: '#4d7c0f', defaultOctave: 4 },
  { id: 'pan_flute', name: 'Pan Flute', category: 'Woodwinds', kind: 'soundfont', smplrName: 'pan_flute', color: '#d9f99d', defaultOctave: 4 },

  // SYNTHS & PADS
  { id: 'lead_1_square', name: 'Retro Square Lead', category: 'Synths', kind: 'soundfont', smplrName: 'lead_1_square', color: '#e879f9', defaultOctave: 4 },
  { id: 'lead_2_sawtooth', name: 'Supersaw Synth Lead', category: 'Synths', kind: 'soundfont', smplrName: 'lead_2_sawtooth', color: '#d946ef', defaultOctave: 4 },
  { id: 'pad_2_warm', name: 'Warm Analog Pad', category: 'Synths', kind: 'soundfont', smplrName: 'pad_2_warm', color: '#c026d3', defaultOctave: 4 },
  { id: 'pad_3_polysynth', name: 'Polysynth Lush Pad', category: 'Synths', kind: 'soundfont', smplrName: 'pad_3_polysynth', color: '#f0abfc', defaultOctave: 4 },
  { id: 'synth_brass_1', name: '80s Synth Brass', category: 'Synths', kind: 'soundfont', smplrName: 'synth_brass_1', color: '#a21caf', defaultOctave: 4 },
  { id: 'tone_analog_lead', name: 'Pro Analog PolySynth', category: 'Synths', kind: 'synth', smplrName: 'analog_poly', color: '#f472b6', defaultOctave: 4 },
  { id: 'tone_fm_bell', name: 'FM Crystal Pluck', category: 'Synths', kind: 'synth', smplrName: 'fm_bell', color: '#38bdf8', defaultOctave: 4 },

  // MALLET & WORLD
  { id: 'marimba', name: 'Concert Marimba', category: 'Mallet & World', kind: 'soundfont', smplrName: 'marimba', color: '#b8c17b', defaultOctave: 4 },
  { id: 'vibraphone', name: 'Jazz Vibraphone', category: 'Mallet & World', kind: 'soundfont', smplrName: 'vibraphone', color: '#a3a375', defaultOctave: 4 },
  { id: 'kalimba', name: 'African Kalimba', category: 'Mallet & World', kind: 'soundfont', smplrName: 'kalimba', color: '#ca8a04', defaultOctave: 4 },
  { id: 'steel_drums', name: 'Caribbean Steel Drums', category: 'Mallet & World', kind: 'soundfont', smplrName: 'steel_drums', color: '#eab308', defaultOctave: 4 },
  { id: 'sitar', name: 'Indian Sitar', category: 'Mallet & World', kind: 'soundfont', smplrName: 'sitar', color: '#d97706', defaultOctave: 3 },
  { id: 'koto', name: 'Japanese Koto', category: 'Mallet & World', kind: 'soundfont', smplrName: 'koto', color: '#f59e0b', defaultOctave: 4 },
  { id: 'timpani', name: 'Orchestral Timpani', category: 'Mallet & World', kind: 'soundfont', smplrName: 'timpani', color: '#b45309', defaultOctave: 2 },
]

const byId = new Map(INSTRUMENTS.map(i => [i.id, i]))

export function getInstrumentById(id: string): InstrumentDef {
  return byId.get(id) ?? INSTRUMENTS[0]
}
