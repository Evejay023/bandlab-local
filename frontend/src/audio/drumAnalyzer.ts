import type { StemName } from './StemAudioEngine'

export type DrumPiece = 'kick' | 'snare' | 'hihat' | 'rack_tom' | 'floor_tom' | 'crash' | 'ride'

export type DrumPieceMeta = {
  id: DrumPiece
  label: string
  short: string
  color: string
}

export const DRUM_PIECES: DrumPieceMeta[] = [
  { id: 'kick', label: 'Kick', short: 'KICK', color: '#f97316' },
  { id: 'snare', label: 'Snare', short: 'SNARE', color: '#fb7185' },
  { id: 'hihat', label: 'Hi-Hat', short: 'HH', color: '#facc15' },
  { id: 'rack_tom', label: 'Rack Tom', short: 'R-TOM', color: '#38bdf8' },
  { id: 'floor_tom', label: 'Floor Tom', short: 'F-TOM', color: '#2dd4bf' },
  { id: 'crash', label: 'Crash', short: 'CRASH', color: '#34d399' },
  { id: 'ride', label: 'Ride', short: 'RIDE', color: '#c084fc' },
]

export type DrumHit = {
  piece: DrumPiece
  time: number
  velocity: number
}

export type DrumAnalysis = {
  mode: 'isolated' | 'spectral' | 'demo'
  bpm: number
  duration: number
  frameRate: number
  envelopes: Record<DrumPiece, Float32Array>
  hits: DrumHit[]
}

const FRAME_RATE = 100 // 10ms resolution

function monoMix(buf: AudioBuffer): Float32Array {
  const len = buf.length
  const out = new Float32Array(len)
  const ch = buf.numberOfChannels
  for (let c = 0; c < ch; c++) {
    const data = buf.getChannelData(c)
    for (let i = 0; i < len; i++) out[i] += data[i] / ch
  }
  return out
}

function normalize(arr: Float32Array): Float32Array {
  let peak = 0
  for (let i = 0; i < arr.length; i++) if (arr[i] > peak) peak = arr[i]
  if (peak < 1e-4) return arr
  const scale = 1 / peak
  for (let i = 0; i < arr.length; i++) arr[i] = Math.min(1, arr[i] * scale)
  return arr
}

function envelopeFromBuffer(buf: AudioBuffer, totalFrames: number): Float32Array {
  const env = new Float32Array(totalFrames)
  const mono = monoMix(buf)
  const hop = Math.max(1, Math.floor(buf.sampleRate / FRAME_RATE))
  for (let f = 0; f < totalFrames; f++) {
    const s = f * hop
    const e = Math.min(mono.length, s + hop)
    if (s >= mono.length) break
    let sumSq = 0
    for (let i = s; i < e; i++) sumSq += mono[i] * mono[i]
    env[f] = Math.sqrt(sumSq / Math.max(1, e - s))
  }
  return normalize(env)
}

function splitTomsEnvelope(buf: AudioBuffer, totalFrames: number): { rack: Float32Array; floor: Float32Array } {
  const rack = new Float32Array(totalFrames)
  const floor = new Float32Array(totalFrames)
  const mono = monoMix(buf)
  const sr = buf.sampleRate
  const hop = Math.max(1, Math.floor(sr / FRAME_RATE))
  // 1-pole low-pass at ~145 Hz separates deep Floor Tom from higher Rack Tom
  const aLow = 1 - Math.exp((-2 * Math.PI * 145) / sr)
  let lp = 0
  for (let f = 0; f < totalFrames; f++) {
    const s = f * hop
    const e = Math.min(mono.length, s + hop)
    if (s >= mono.length) break
    let loSq = 0
    let hiSq = 0
    for (let i = s; i < e; i++) {
      const x = mono[i]
      lp += aLow * (x - lp)
      const hi = x - lp
      loSq += lp * lp
      hiSq += hi * hi
    }
    const n = Math.max(1, e - s)
    const loRms = Math.sqrt(loSq / n)
    const hiRms = Math.sqrt(hiSq / n)
    if (loRms >= hiRms * 0.92) {
      floor[f] = loRms
      rack[f] = hiRms * 0.35
    } else {
      rack[f] = hiRms
      floor[f] = loRms * 0.35
    }
  }
  return { rack: normalize(rack), floor: normalize(floor) }
}

function spectralSplitDrums(buf: AudioBuffer, totalFrames: number): Record<DrumPiece, Float32Array> {
  const mono = monoMix(buf)
  const sr = buf.sampleRate
  const hop = Math.max(1, Math.floor(sr / FRAME_RATE))

  const mkAlpha = (fc: number) => 1 - Math.exp((-2 * Math.PI * fc) / sr)
  const a110 = mkAlpha(110)
  const a220 = mkAlpha(220)
  const a650 = mkAlpha(650)
  const a3200 = mkAlpha(3200)
  const a7500 = mkAlpha(7500)

  let lp110 = 0, lp220 = 0, lp650 = 0, lp3200 = 0, lp7500 = 0

  const kick = new Float32Array(totalFrames)
  const snare = new Float32Array(totalFrames)
  const hihat = new Float32Array(totalFrames)
  const rack_tom = new Float32Array(totalFrames)
  const floor_tom = new Float32Array(totalFrames)
  const crash = new Float32Array(totalFrames)
  const ride = new Float32Array(totalFrames)

  for (let f = 0; f < totalFrames; f++) {
    const s = f * hop
    const e = Math.min(mono.length, s + hop)
    if (s >= mono.length) break
    let bSub = 0, bLowMid = 0, bMid = 0, bUpperMid = 0, bHi = 0, bAir = 0
    for (let i = s; i < e; i++) {
      const x = mono[i]
      lp110 += a110 * (x - lp110)
      lp220 += a220 * (x - lp220)
      lp650 += a650 * (x - lp650)
      lp3200 += a3200 * (x - lp3200)
      lp7500 += a7500 * (x - lp7500)

      const sub = lp110
      const lowMid = lp220 - lp110
      const mid = lp650 - lp220
      const upperMid = lp3200 - lp650
      const hi = lp7500 - lp3200
      const air = x - lp7500

      bSub += sub * sub
      bLowMid += lowMid * lowMid
      bMid += mid * mid
      bUpperMid += upperMid * upperMid
      bHi += hi * hi
      bAir += air * air
    }
    const n = Math.max(1, e - s)
    const rSub = Math.sqrt(bSub / n)
    const rLowMid = Math.sqrt(bLowMid / n)
    const rMid = Math.sqrt(bMid / n)
    const rUpperMid = Math.sqrt(bUpperMid / n)
    const rHi = Math.sqrt(bHi / n)
    const rAir = Math.sqrt(bAir / n)

    kick[f] = rSub
    snare[f] = rMid * 0.55 + rUpperMid * 0.85
    floor_tom[f] = Math.max(0, rLowMid - rSub * 0.55 - rUpperMid * 0.35)
    rack_tom[f] = Math.max(0, rMid - rUpperMid * 0.65)
    hihat[f] = rAir * 0.9 + rHi * 0.35
    ride[f] = Math.max(0, rHi - rAir * 0.5)
    crash[f] = (rHi * 0.6 + rAir * 0.6) * (rUpperMid > 0.04 ? 1.15 : 0.7)
  }

  return {
    kick: normalize(kick),
    snare: normalize(snare),
    hihat: normalize(hihat),
    rack_tom: normalize(rack_tom),
    floor_tom: normalize(floor_tom),
    crash: normalize(crash),
    ride: normalize(ride),
  }
}

function detectHits(envelopes: Record<DrumPiece, Float32Array>): DrumHit[] {
  const hits: DrumHit[] = []
  const thresholds: Record<DrumPiece, { minVal: number; mult: number; cooldown: number }> = {
    kick: { minVal: 0.24, mult: 1.45, cooldown: 10 },
    snare: { minVal: 0.24, mult: 1.5, cooldown: 10 },
    hihat: { minVal: 0.18, mult: 1.38, cooldown: 7 },
    rack_tom: { minVal: 0.28, mult: 1.65, cooldown: 12 },
    floor_tom: { minVal: 0.28, mult: 1.65, cooldown: 12 },
    crash: { minVal: 0.32, mult: 1.75, cooldown: 28 },
    ride: { minVal: 0.22, mult: 1.5, cooldown: 11 },
  }

  for (const piece of Object.keys(thresholds) as DrumPiece[]) {
    const env = envelopes[piece]
    const { minVal, mult, cooldown } = thresholds[piece]
    let lastHit = -cooldown
    for (let i = 2; i < env.length - 1; i++) {
      const v = env[i]
      if (v < minVal || i - lastHit < cooldown) continue
      if (v < env[i - 1] || v < env[i + 1]) continue
      let avg = 0
      const wStart = Math.max(0, i - 14)
      for (let j = wStart; j < i; j++) avg += env[j]
      avg /= Math.max(1, i - wStart)
      if (v >= avg * mult && v - env[i - 2] > 0.06) {
        hits.push({ piece, time: i / FRAME_RATE, velocity: Math.min(1, v) })
        lastHit = i
      }
    }
  }
  hits.sort((a, b) => a.time - b.time)
  return hits
}

function estimateBpm(kick: Float32Array, snare: Float32Array): number {
  const n = Math.min(kick.length, FRAME_RATE * 60) // analyze up to first 60s
  if (n < FRAME_RATE * 4) return 120
  const onset = new Float32Array(n)
  for (let i = 1; i < n; i++) {
    const dk = Math.max(0, kick[i] - kick[i - 1])
    const ds = Math.max(0, snare[i] - snare[i - 1])
    onset[i] = dk * 1.15 + ds
  }

  // Autocorrelation across 62..176 BPM
  const minLag = Math.floor((60 / 176) * FRAME_RATE)
  const maxLag = Math.ceil((60 / 62) * FRAME_RATE)
  let bestLag = Math.round((60 / 120) * FRAME_RATE)
  let bestScore = -1

  for (let lag = minLag; lag <= maxLag; lag++) {
    let score = 0
    for (let i = 0; i < n - lag; i += 2) score += onset[i] * onset[i + lag]
    // Slight perceptual weighting toward 72–148 BPM
    const candBpm = (60 * FRAME_RATE) / lag
    const weight = candBpm >= 72 && candBpm <= 148 ? 1.12 : 1.0
    if (score * weight > bestScore) {
      bestScore = score * weight
      bestLag = lag
    }
  }
  return Math.round((60 * FRAME_RATE) / bestLag)
}

export function buildDemoDrumAnalysis(): DrumAnalysis {
  const bpm = 96
  const duration = 30
  const totalFrames = duration * FRAME_RATE
  const empty = () => new Float32Array(totalFrames)
  const envelopes: Record<DrumPiece, Float32Array> = {
    kick: empty(), snare: empty(), hihat: empty(),
    rack_tom: empty(), floor_tom: empty(), crash: empty(), ride: empty(),
  }
  const hits: DrumHit[] = []
  const stepSec = 60 / bpm / 4
  const totalSteps = Math.floor(duration / stepSec)
  for (let s = 0; s < totalSteps; s++) {
    const t = s * stepSec
    const step16 = s % 16
    const bar = Math.floor(s / 16)
    const add = (p: DrumPiece, vel: number) => {
      hits.push({ piece: p, time: t, velocity: vel })
      const f = Math.floor(t * FRAME_RATE)
      for (let k = 0; k < 8 && f + k < totalFrames; k++) {
        envelopes[p][f + k] = Math.max(envelopes[p][f + k], vel * Math.exp(-k * 0.45))
      }
    }
    if (step16 === 0 || step16 === 6 || step16 === 8) add('kick', 0.95)
    if (step16 === 4 || step16 === 12) add('snare', 0.92)
    if (step16 % 2 === 0) add(bar % 2 === 0 ? 'hihat' : 'ride', 0.68)
    if (step16 === 0 && bar % 4 === 0) add('crash', 0.88)
    if (bar % 4 === 3 && step16 === 14) add('rack_tom', 0.82)
    if (bar % 4 === 3 && step16 === 15) add('floor_tom', 0.86)
  }
  return { mode: 'demo', bpm, duration, frameRate: FRAME_RATE, envelopes, hits }
}

export function analyzeDrums(getBuffer: (name: StemName) => AudioBuffer | undefined, duration: number): DrumAnalysis {
  const kickBuf = getBuffer('kick')
  const snareBuf = getBuffer('snare')
  const hihatBuf = getBuffer('hihat')
  const tomsBuf = getBuffer('toms')
  const rideBuf = getBuffer('ride')
  const crashBuf = getBuffer('crash')
  const drumsBuf = getBuffer('drums')

  if (!duration || (!kickBuf && !drumsBuf)) {
    return buildDemoDrumAnalysis()
  }

  const totalFrames = Math.max(10, Math.ceil(duration * FRAME_RATE))
  const zeros = () => new Float32Array(totalFrames)

  if (kickBuf || snareBuf || hihatBuf) {
    const tomsSplit = tomsBuf ? splitTomsEnvelope(tomsBuf, totalFrames) : { rack: zeros(), floor: zeros() }
    const envelopes: Record<DrumPiece, Float32Array> = {
      kick: kickBuf ? envelopeFromBuffer(kickBuf, totalFrames) : zeros(),
      snare: snareBuf ? envelopeFromBuffer(snareBuf, totalFrames) : zeros(),
      hihat: hihatBuf ? envelopeFromBuffer(hihatBuf, totalFrames) : zeros(),
      rack_tom: tomsSplit.rack,
      floor_tom: tomsSplit.floor,
      crash: crashBuf ? envelopeFromBuffer(crashBuf, totalFrames) : zeros(),
      ride: rideBuf ? envelopeFromBuffer(rideBuf, totalFrames) : zeros(),
    }
    const hits = detectHits(envelopes)
    const bpm = estimateBpm(envelopes.kick, envelopes.snare)
    return { mode: 'isolated', bpm, duration, frameRate: FRAME_RATE, envelopes, hits }
  }

  const envelopes = spectralSplitDrums(drumsBuf!, totalFrames)
  const hits = detectHits(envelopes)
  const bpm = estimateBpm(envelopes.kick, envelopes.snare)
  return { mode: 'spectral', bpm, duration, frameRate: FRAME_RATE, envelopes, hits }
}
