import type { StemName } from './StemAudioEngine'

export const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'] as const
export const NOTE_NAMES_FLAT = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'] as const
const FLAT_MAJOR_ROOTS = new Set([1, 3, 5, 6, 8, 10])
const FLAT_MINOR_ROOTS = new Set([0, 2, 3, 5, 7, 10])

export type ChordQuality = 'maj' | 'min' | '7' | 'maj7' | 'm7' | 'sus4' | 'dim'

export function shouldUseFlats(keyRoot: number, keyMode: 'Major' | 'Minor'): boolean {
  const r = ((keyRoot % 12) + 12) % 12
  return keyMode === 'Minor' ? FLAT_MINOR_ROOTS.has(r) : FLAT_MAJOR_ROOTS.has(r)
}

export function noteLabel(pc: number, useFlats = false): string {
  const idx = ((pc % 12) + 12) % 12
  return (useFlats ? NOTE_NAMES_FLAT : NOTE_NAMES)[idx]
}

export type ChordSegment = {
  chord: string
  root: number // 0..11
  quality: ChordQuality
  pitchClasses: number[]
  start: number
  end: number
}

export type InstrumentGroup = 'vocals' | 'drums' | 'bass' | 'guitar' | 'piano' | 'other'

export type HarmonyAnalysis = {
  mode: 'nnls_viterbi_v3' | 'nnls_viterbi_v2' | 'cqt_viterbi' | 'isolated' | 'demo'
  key: string
  keyRoot: number
  keyMode: 'Major' | 'Minor'
  useFlats?: boolean
  bpm?: number
  tuningCents?: number
  duration: number
  frameRate: number
  segments: ChordSegment[]
  instrumentEnvelopes: Record<InstrumentGroup, Float32Array>
}

export type BackendAnalysisResponse = {
  mode: string
  key: string
  keyRoot: number
  keyMode: 'Major' | 'Minor'
  useFlats?: boolean
  bpm: number
  tuningCents?: number
  duration: number
  segments: ChordSegment[]
}

export type GuitarVoicing = {
  frets: [number, number, number, number, number, number] // Low E to High e (-1 = mute, 0 = open)
  baseFret: number
  barre?: number
}

// Krumhansl-Schmuckler major & minor key profiles
const KS_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
const KS_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

const CHORD_INTERVALS: Record<ChordQuality, number[]> = {
  maj: [0, 4, 7],
  min: [0, 3, 7],
  '7': [0, 4, 7, 10],
  maj7: [0, 4, 7, 11],
  m7: [0, 3, 7, 10],
  sus4: [0, 5, 7],
  dim: [0, 3, 6],
}

export function formatChord(root: number, quality: ChordQuality, useFlats = false): string {
  const n = noteLabel(root, useFlats)
  if (quality === 'maj') return n
  if (quality === 'min') return `${n}m`
  return `${n}${quality}`
}

// Standard musician guitar chord voicings (open shapes + movable E/A-shape barres)
const OPEN_VOICINGS: Record<string, GuitarVoicing> = {
  C:     { frets: [-1, 3, 2, 0, 1, 0], baseFret: 1 },
  Cm:    { frets: [-1, 3, 5, 5, 4, 3], baseFret: 3, barre: 3 },
  C7:    { frets: [-1, 3, 2, 3, 1, 0], baseFret: 1 },
  Cmaj7: { frets: [-1, 3, 2, 0, 0, 0], baseFret: 1 },
  Cm7:   { frets: [-1, 3, 5, 3, 4, 3], baseFret: 3, barre: 3 },
  Csus4: { frets: [-1, 3, 3, 0, 1, 1], baseFret: 1 },
  D:     { frets: [-1, -1, 0, 2, 3, 2], baseFret: 1 },
  Dm:    { frets: [-1, -1, 0, 2, 3, 1], baseFret: 1 },
  D7:    { frets: [-1, -1, 0, 2, 1, 2], baseFret: 1 },
  Dmaj7: { frets: [-1, -1, 0, 2, 2, 2], baseFret: 1 },
  Dm7:   { frets: [-1, -1, 0, 2, 1, 1], baseFret: 1 },
  Dsus4: { frets: [-1, -1, 0, 2, 3, 3], baseFret: 1 },
  E:     { frets: [0, 2, 2, 1, 0, 0], baseFret: 1 },
  Em:    { frets: [0, 2, 2, 0, 0, 0], baseFret: 1 },
  E7:    { frets: [0, 2, 0, 1, 0, 0], baseFret: 1 },
  Emaj7: { frets: [0, 2, 1, 1, 0, 0], baseFret: 1 },
  Em7:   { frets: [0, 2, 0, 0, 0, 0], baseFret: 1 },
  Esus4: { frets: [0, 2, 2, 2, 0, 0], baseFret: 1 },
  F:     { frets: [1, 3, 3, 2, 1, 1], baseFret: 1, barre: 1 },
  Fm:    { frets: [1, 3, 3, 1, 1, 1], baseFret: 1, barre: 1 },
  F7:    { frets: [1, 3, 1, 2, 1, 1], baseFret: 1, barre: 1 },
  Fmaj7: { frets: [-1, -1, 3, 2, 1, 0], baseFret: 1 },
  Fm7:   { frets: [1, 3, 1, 1, 1, 1], baseFret: 1, barre: 1 },
  G:     { frets: [3, 2, 0, 0, 0, 3], baseFret: 1 },
  Gm:    { frets: [3, 5, 5, 3, 3, 3], baseFret: 3, barre: 3 },
  G7:    { frets: [3, 2, 0, 0, 0, 1], baseFret: 1 },
  Gmaj7: { frets: [3, 2, 0, 0, 0, 2], baseFret: 1 },
  Gm7:   { frets: [3, 5, 3, 3, 3, 3], baseFret: 3, barre: 3 },
  Gsus4: { frets: [3, 3, 0, 0, 1, 3], baseFret: 1 },
  A:     { frets: [-1, 0, 2, 2, 2, 0], baseFret: 1 },
  Am:    { frets: [-1, 0, 2, 2, 1, 0], baseFret: 1 },
  A7:    { frets: [-1, 0, 2, 0, 2, 0], baseFret: 1 },
  Amaj7: { frets: [-1, 0, 2, 1, 2, 0], baseFret: 1 },
  Am7:   { frets: [-1, 0, 2, 0, 1, 0], baseFret: 1 },
  Asus4: { frets: [-1, 0, 2, 2, 3, 0], baseFret: 1 },
  B:     { frets: [-1, 2, 4, 4, 4, 2], baseFret: 2, barre: 2 },
  Bm:    { frets: [-1, 2, 4, 4, 3, 2], baseFret: 2, barre: 2 },
  B7:    { frets: [-1, 2, 1, 2, 0, 2], baseFret: 1 },
  Bm7:   { frets: [-1, 2, 4, 2, 3, 2], baseFret: 2, barre: 2 },
}

export function getGuitarVoicing(root: number, quality: ChordQuality): GuitarVoicing {
  const name = formatChord(root, quality, false)
  if (OPEN_VOICINGS[name]) return OPEN_VOICINGS[name]
  // Movable E-shape barre from Low E (E = pitch class 4)
  const fret = ((root - 4) + 12) % 12 || 12
  if (quality === 'min') {
    return { frets: [fret, fret + 2, fret + 2, fret, fret, fret], baseFret: fret, barre: fret }
  }
  if (quality === '7') {
    return { frets: [fret, fret + 2, fret, fret + 1, fret, fret], baseFret: fret, barre: fret }
  }
  if (quality === 'maj7') {
    return { frets: [fret, -1, fret + 1, fret + 1, fret, -1], baseFret: fret }
  }
  if (quality === 'm7') {
    return { frets: [fret, fret + 2, fret, fret, fret, fret], baseFret: fret, barre: fret }
  }
  if (quality === 'sus4') {
    return { frets: [fret, fret + 2, fret + 2, fret + 2, fret, fret], baseFret: fret, barre: fret }
  }
  if (quality === 'dim') {
    return { frets: [-1, -1, fret, fret + 1, fret, fret + 1], baseFret: fret }
  }
  return { frets: [fret, fret + 2, fret + 2, fret + 1, fret, fret], baseFret: fret, barre: fret }
}

// 4-string Bass root position (E=4, A=9, D=2, G=7)
export function getBassRoot(root: number): { stringIdx: number; fret: number; stringName: string } {
  const openNotes = [4, 9, 2, 7] // E A D G
  const names = ['E', 'A', 'D', 'G']
  // Prefer lowest fret on E or A string (0..7)
  let best = { stringIdx: 0, fret: ((root - 4) + 12) % 12, stringName: 'E' }
  for (let s = 0; s < 2; s++) {
    const f = ((root - openNotes[s]) + 12) % 12
    if (f < best.fret) best = { stringIdx: s, fret: f, stringName: names[s] }
  }
  return best
}

function mixBuffersToMono(buffers: AudioBuffer[], maxLen: number): Float32Array {
  const out = new Float32Array(maxLen)
  if (!buffers.length) return out
  const scale = 1 / buffers.length
  for (const buf of buffers) {
    const len = Math.min(maxLen, buf.length)
    const ch = buf.numberOfChannels
    for (let c = 0; c < ch; c++) {
      const data = buf.getChannelData(c)
      const w = scale / ch
      for (let i = 0; i < len; i++) out[i] += data[i] * w
    }
  }
  return out
}

function computeEnvelope(buffers: AudioBuffer[], duration: number, rate: number): Float32Array {
  const frames = Math.max(10, Math.ceil(duration * rate))
  const env = new Float32Array(frames)
  if (!buffers.length) return env
  let peak = 0
  for (const buf of buffers) {
    const data = buf.getChannelData(0)
    const hop = Math.max(1, Math.floor(buf.sampleRate / rate))
    for (let f = 0; f < frames; f++) {
      const s = f * hop
      const e = Math.min(data.length, s + hop)
      if (s >= data.length) break
      let sum = 0
      // Stride by 4 for blazing speed
      let count = 0
      for (let i = s; i < e; i += 4) { sum += data[i] * data[i]; count++ }
      const rms = Math.sqrt(sum / Math.max(1, count))
      env[f] += rms / buffers.length
      if (env[f] > peak) peak = env[f]
    }
  }
  if (peak > 1e-4) {
    const inv = 1 / peak
    for (let i = 0; i < frames; i++) env[i] = Math.min(1, env[i] * inv)
  }
  return env
}

function goertzelMag(samples: Float32Array, start: number, len: number, freq: number, sr: number): number {
  const w = (2 * Math.PI * freq) / sr
  const coeff = 2 * Math.cos(w)
  let s0 = 0, s1 = 0, s2 = 0
  const end = Math.min(samples.length, start + len)
  for (let i = start; i < end; i++) {
    s0 = samples[i] + coeff * s1 - s2
    s2 = s1
    s1 = s0
  }
  return Math.max(0, s1 * s1 + s2 * s2 - coeff * s1 * s2)
}

function detectKeyFromChroma(globalChroma: Float64Array): { key: string; keyRoot: number; keyMode: 'Major' | 'Minor' } {
  let bestScore = -1e9
  let bestRoot = 0
  let bestMode: 'Major' | 'Minor' = 'Major'

  const meanC = globalChroma.reduce((a, b) => a + b, 0) / 12
  for (let root = 0; root < 12; root++) {
    for (const [profile, mode] of [[KS_MAJOR, 'Major'], [KS_MINOR, 'Minor']] as const) {
      const meanP = profile.reduce((a, b) => a + b, 0) / 12
      let num = 0, denC = 0, denP = 0
      for (let i = 0; i < 12; i++) {
        const dc = globalChroma[(root + i) % 12] - meanC
        const dp = profile[i] - meanP
        num += dc * dp
        denC += dc * dc
        denP += dp * dp
      }
      const corr = num / Math.sqrt(Math.max(1e-9, denC * denP))
      if (corr > bestScore) {
        bestScore = corr
        bestRoot = root
        bestMode = mode
      }
    }
  }
  return { key: `${NOTE_NAMES[bestRoot]} ${bestMode}`, keyRoot: bestRoot, keyMode: bestMode }
}

export function buildDemoHarmonyAnalysis(): HarmonyAnalysis {
  const duration = 30
  const rate = 20
  const frames = duration * rate
  const mkWave = (phase: number, base: number) =>
    Float32Array.from({ length: frames }, (_, i) => Math.max(0.08, Math.min(0.95, base + 0.35 * Math.abs(Math.sin(i * 0.14 + phase)))))

  // Classic G - D - Em - C worship progression
  const prog: Array<{ root: number; quality: ChordQuality }> = [
    { root: 7, quality: 'maj' },
    { root: 2, quality: 'maj' },
    { root: 4, quality: 'min' },
    { root: 0, quality: 'maj' },
  ]
  const segments: ChordSegment[] = []
  const chordDur = 2.5
  let t = 0
  let idx = 0
  while (t < duration) {
    const p = prog[idx % prog.length]
    segments.push({
      chord: formatChord(p.root, p.quality),
      root: p.root,
      quality: p.quality,
      pitchClasses: CHORD_INTERVALS[p.quality].map(iv => (p.root + iv) % 12),
      start: t,
      end: Math.min(duration, t + chordDur),
    })
    t += chordDur
    idx++
  }

  return {
    mode: 'demo',
    key: 'G Major',
    keyRoot: 7,
    keyMode: 'Major',
    duration,
    frameRate: rate,
    segments,
    instrumentEnvelopes: {
      vocals: mkWave(0.2, 0.45),
      drums: mkWave(1.1, 0.52),
      bass: mkWave(2.0, 0.48),
      guitar: mkWave(2.9, 0.44),
      piano: mkWave(3.8, 0.50),
      other: mkWave(4.7, 0.36),
    },
  }
}

export function analyzeHarmony(getBuffer: (name: StemName) => AudioBuffer | undefined, duration: number): HarmonyAnalysis {
  const harmonicStems: StemName[] = ['piano', 'guitar', 'bass', 'other', 'wind_brass']
  const harmonicBufs = harmonicStems.map(getBuffer).filter((b): b is AudioBuffer => Boolean(b))
  const bassBuf = getBuffer('bass')

  if (!duration || !harmonicBufs.length) {
    return buildDemoHarmonyAnalysis()
  }

  const sr = harmonicBufs[0].sampleRate
  const maxLen = Math.max(...harmonicBufs.map(b => b.length))

  // Decimate to ~4000 Hz for fast, accurate harmonic pitch-class analysis (65 Hz - 1046 Hz)
  const dec = Math.max(1, Math.floor(sr / 4000))
  const effSr = sr / dec
  const rawMono = mixBuffersToMono(harmonicBufs, maxLen)
  const dsLen = Math.floor(rawMono.length / dec)
  const dsHarmonic = new Float32Array(dsLen)
  for (let i = 0; i < dsLen; i++) dsHarmonic[i] = rawMono[i * dec]

  let dsBass: Float32Array | null = null
  if (bassBuf) {
    const bMono = mixBuffersToMono([bassBuf], bassBuf.length)
    const bLen = Math.floor(bMono.length / dec)
    dsBass = new Float32Array(bLen)
    for (let i = 0; i < bLen; i++) dsBass[i] = bMono[i * dec]
  }

  // Analyze every 0.35s frame
  const stepSec = 0.35
  const hop = Math.max(256, Math.floor(effSr * stepSec))
  const win = Math.min(2048, hop * 2)
  const numFrames = Math.max(1, Math.floor(dsLen / hop))

  const globalChroma = new Float64Array(12)
  const frameChords: Array<{ root: number; quality: ChordQuality; energy: number }> = []

  // Precompute MIDI frequencies for octaves 2..5 (MIDI 36..83)
  const midiFreqs: Array<{ pc: number; freq: number; isBass: boolean }> = []
  for (let m = 36; m <= 83; m++) {
    midiFreqs.push({
      pc: m % 12,
      freq: 440 * Math.pow(2, (m - 69) / 12),
      isBass: m <= 55,
    })
  }

  for (let f = 0; f < numFrames; f++) {
    const start = f * hop
    const chroma = new Float64Array(12)
    let totalE = 0

    for (const { pc, freq, isBass } of midiFreqs) {
      const mag = Math.sqrt(goertzelMag(dsHarmonic, start, win, freq, effSr))
      chroma[pc] += mag
      totalE += mag
      if (dsBass && isBass && start < dsBass.length) {
        const bMag = Math.sqrt(goertzelMag(dsBass, start, win, freq, effSr))
        chroma[pc] += bMag * 0.75
      }
    }

    for (let i = 0; i < 12; i++) globalChroma[i] += chroma[i]

    // Match best chord template (Major / Minor / 7th)
    let bestRoot = 0
    let bestQual: ChordQuality = 'maj'
    let bestScore = -1e9
    const norm = Math.sqrt(chroma.reduce((s, v) => s + v * v, 0)) || 1

    for (let root = 0; root < 12; root++) {
      for (const qual of ['maj', 'min', '7'] as ChordQuality[]) {
        const ivs = CHORD_INTERVALS[qual]
        let hit = 0
        for (let k = 0; k < ivs.length; k++) {
          const weight = k === 0 ? 1.35 : (k === 1 ? 1.15 : 1.0)
          hit += (chroma[(root + ivs[k]) % 12] / norm) * weight
        }
        // Slight preference for clean triads over 7ths unless 7th tone is strong
        const penalty = qual === '7' ? 0.24 : 0
        const score = hit / ivs.length - penalty
        if (score > bestScore) {
          bestScore = score
          bestRoot = root
          bestQual = qual
        }
      }
    }
    frameChords.push({ root: bestRoot, quality: bestQual, energy: totalE })
  }

  // Smooth frameChords using a 5-frame mode filter to prevent noisy rapid flickering
  const smoothed = frameChords.map((_, i) => {
    const counts = new Map<string, { count: number; root: number; quality: ChordQuality }>()
    for (let j = Math.max(0, i - 2); j <= Math.min(frameChords.length - 1, i + 2); j++) {
      const c = frameChords[j]
      const k = `${c.root}:${c.quality}`
      const cur = counts.get(k)
      if (cur) cur.count++
      else counts.set(k, { count: 1, root: c.root, quality: c.quality })
    }
    let best = frameChords[i]
    let bestC = 0
    counts.forEach(v => { if (v.count > bestC) { bestC = v.count; best = { ...v, energy: 1 } } })
    return best
  })

  // Merge consecutive identical chords into ChordSegment[]
  const segments: ChordSegment[] = []
  for (let i = 0; i < smoothed.length; i++) {
    const c = smoothed[i]
    const chordStr = formatChord(c.root, c.quality)
    const start = i * stepSec
    const end = Math.min(duration, (i + 1) * stepSec)
    const prev = segments[segments.length - 1]
    if (prev && prev.chord === chordStr) {
      prev.end = end
    } else {
      segments.push({
        chord: chordStr,
        root: c.root,
        quality: c.quality,
        pitchClasses: CHORD_INTERVALS[c.quality].map(iv => (c.root + iv) % 12),
        start,
        end,
      })
    }
  }

  const { key, keyRoot, keyMode } = detectKeyFromChroma(globalChroma)

  // Compute live 20 Hz envelopes for All-In-One Band Overview
  const envRate = 20
  const pickBufs = (names: StemName[]) => names.map(getBuffer).filter((b): b is AudioBuffer => Boolean(b))
  const instrumentEnvelopes: Record<InstrumentGroup, Float32Array> = {
    vocals: computeEnvelope(pickBufs(['vocals', 'backing_vocals', 'vocal_fx']), duration, envRate),
    drums: computeEnvelope(pickBufs(['drums', 'kick', 'snare', 'hihat', 'toms', 'ride', 'crash']), duration, envRate),
    bass: computeEnvelope(pickBufs(['bass']), duration, envRate),
    guitar: computeEnvelope(pickBufs(['guitar']), duration, envRate),
    piano: computeEnvelope(pickBufs(['piano']), duration, envRate),
    other: computeEnvelope(pickBufs(['other', 'wind_brass']), duration, envRate),
  }

  return {
    mode: 'isolated',
    key,
    keyRoot,
    keyMode,
    duration,
    frameRate: envRate,
    segments,
    instrumentEnvelopes,
  }
}

export function findChordAtTime(segments: ChordSegment[], time: number): { current: ChordSegment | null; next: ChordSegment | null; index: number } {
  if (!segments.length) return { current: null, next: null, index: -1 }
  for (let i = 0; i < segments.length; i++) {
    if (time >= segments[i].start && time <= segments[i].end) {
      return { current: segments[i], next: segments[i + 1] || null, index: i }
    }
  }
  return { current: segments[0], next: segments[1] || null, index: 0 }
}

export function transposeHarmony(analysis: HarmonyAnalysis, semitones: number): HarmonyAnalysis {
  const shift = ((Math.round(semitones) % 12) + 12) % 12
  if (shift === 0) return analysis
  const newKeyRoot = (analysis.keyRoot + shift) % 12
  const useFlats = shouldUseFlats(newKeyRoot, analysis.keyMode)
  const newKey = `${noteLabel(newKeyRoot, useFlats)} ${analysis.keyMode}`
  const segments = analysis.segments.map(seg => {
    const newRoot = (seg.root + shift) % 12
    return {
      ...seg,
      root: newRoot,
      chord: formatChord(newRoot, seg.quality, useFlats),
      pitchClasses: seg.pitchClasses.map(pc => (pc + shift) % 12),
    }
  })
  return {
    ...analysis,
    key: newKey,
    keyRoot: newKeyRoot,
    useFlats,
    segments,
  }
}

export function mergeBackendAnalysis(base: HarmonyAnalysis, backend: BackendAnalysisResponse): HarmonyAnalysis {
  if (!backend || !Array.isArray(backend.segments) || !backend.segments.length) return base
  const keyMode = backend.keyMode === 'Minor' ? 'Minor' : 'Major'
  const keyRoot = typeof backend.keyRoot === 'number' ? backend.keyRoot : base.keyRoot
  const useFlats = typeof backend.useFlats === 'boolean' ? backend.useFlats : shouldUseFlats(keyRoot, keyMode)
  return {
    ...base,
    mode: backend.mode?.startsWith('nnls_viterbi') ? 'nnls_viterbi_v3' : 'cqt_viterbi',
    key: backend.key || base.key,
    keyRoot,
    keyMode,
    useFlats,
    bpm: typeof backend.bpm === 'number' && backend.bpm > 30 ? backend.bpm : base.bpm,
    tuningCents: backend.tuningCents,
    segments: backend.segments,
  }
}

export function findChordsInRange(segments: ChordSegment[], start: number, end: number): ChordSegment[] {
  if (!segments.length) return []
  const result: ChordSegment[] = []
  for (let i = 0; i < segments.length; i++) {
    const s = segments[i]
    if (s.end <= start) continue
    if (s.start >= end) break
    if (!result.length || result[result.length - 1].chord !== s.chord) {
      result.push(s)
    }
    if (result.length >= 4) break
  }
  if (!result.length) {
    const cur = findChordAtTime(segments, start).current
    if (cur) result.push(cur)
  }
  return result
}
