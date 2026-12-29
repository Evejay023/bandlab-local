export type StemName =
  | 'vocals'
  | 'backing_vocals'
  | 'vocal_fx'
  | 'drums'
  | 'kick'
  | 'snare'
  | 'hihat'
  | 'toms'
  | 'ride'
  | 'crash'
  | 'bass'
  | 'guitar'
  | 'piano'
  | 'wind_brass'
  | 'other'
export type StemControl = { name: StemName; muted: boolean; solo: boolean; volume: number }
export type StemSource = { name: StemName; url: string }
type Track = { buffer: AudioBuffer; gain: GainNode; source?: AudioBufferSourceNode }

const DRUM_STEMS = new Set<StemName>(['drums', 'kick', 'snare', 'hihat', 'toms', 'ride', 'crash'])

export class StemAudioEngine {
  private ctx = new AudioContext()
  private harmonicBus: GainNode
  private drumsBus: GainNode
  private pitchNode: AudioWorkletNode | null = null
  private workletReady: Promise<void> | null = null
  private tracks = new Map<StemName, Track>()
  private anchorTime = 0
  private anchorPosition = 0
  private position = 0
  private playing = false
  duration = 0
  trimStart = 0
  trimEnd = 0
  isLooping = false
  playbackRate = 1
  transposeSemitones = 0
  peaks = new Map<StemName, Float32Array>()

  constructor() {
    this.harmonicBus = this.ctx.createGain()
    this.drumsBus = this.ctx.createGain()
    this.harmonicBus.connect(this.ctx.destination)
    this.drumsBus.connect(this.ctx.destination)
    this.initPitchWorklet()
  }

  private initPitchWorklet() {
    if (!this.ctx.audioWorklet) return
    this.workletReady = this.ctx.audioWorklet
      .addModule('/pitch-shift-worklet.js')
      .then(() => {
        const node = new AudioWorkletNode(this.ctx, 'pitch-shift-processor', {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          outputChannelCount: [2],
        })
        this.harmonicBus.disconnect()
        this.harmonicBus.connect(node)
        node.connect(this.ctx.destination)
        this.pitchNode = node
        const param = node.parameters.get('semitones')
        if (param) param.setValueAtTime(this.transposeSemitones, this.ctx.currentTime)
      })
      .catch(() => {
        // Fallback safely to direct destination if AudioWorklet unavailable
        this.pitchNode = null
      })
  }

  async load(stems: StemSource[], baseUrl: string, signal?: AbortSignal) {
    const decoded = await Promise.all(stems.map(async stem => {
      const response = await fetch(new URL(stem.url, baseUrl), { signal })
      if (!response.ok) throw new Error('Could not load ' + stem.name)
      const buffer = await this.ctx.decodeAudioData(await response.arrayBuffer())
      return { name: stem.name, buffer }
    }))
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    this.pause()
    this.tracks.forEach(t => t.gain.disconnect())
    this.tracks.clear()
    this.peaks.clear()
    this.duration = Math.max(...decoded.map(d => d.buffer.duration), 0)
    this.trimStart = 0
    this.trimEnd = this.duration
    this.position = 0
    this.isLooping = false
    for (const { name, buffer } of decoded) {
      const gain = this.ctx.createGain()
      gain.connect(DRUM_STEMS.has(name) ? this.drumsBus : this.harmonicBus)
      gain.gain.setTargetAtTime(1, this.ctx.currentTime, 0.015)
      this.tracks.set(name, { buffer, gain })
      const count = 1200
      const peaks = new Float32Array(count)
      const channels = Array.from({ length: buffer.numberOfChannels }, (_, i) => buffer.getChannelData(i))
      for (let i = 0; i < count; i++) {
        const start = Math.floor(i * buffer.length / count)
        const end = Math.floor((i + 1) * buffer.length / count)
        let peak = 0
        for (const channel of channels) for (let j = start; j < end; j++) peak = Math.max(peak, Math.abs(channel[j]))
        peaks[i] = peak
      }
      this.peaks.set(name, peaks)
    }
  }

  get isPlaying() { return this.playing }
  getBuffer(name: StemName): AudioBuffer | undefined { return this.tracks.get(name)?.buffer }
  getLoadedStemNames(): StemName[] { return Array.from(this.tracks.keys()) }
  get currentTime() {
    if (!this.playing) return this.position
    const elapsed = Math.max(0, this.ctx.currentTime - this.anchorTime) * this.playbackRate
    let p = this.anchorPosition + elapsed
    if (this.isLooping && this.trimEnd > this.trimStart && p >= this.trimEnd)
      p = this.trimStart + (p - this.trimStart) % (this.trimEnd - this.trimStart)
    if (!this.isLooping && p >= this.duration) {
      this.stopSources()
      this.playing = false
      this.position = this.duration
      return this.duration
    }
    return Math.min(p, this.duration)
  }
  private stopSources() {
    this.tracks.forEach(t => {
      if (t.source) { try { t.source.stop() } catch { /* already ended */ } t.source.disconnect(); t.source = undefined }
    })
  }
  async play() {
    if (!this.duration || this.playing) return
    if (this.ctx.state !== 'running') await this.ctx.resume()
    if (this.playing) return
    if (this.position >= this.duration || (this.isLooping && (this.position < this.trimStart || this.position >= this.trimEnd)))
      this.position = this.isLooping ? this.trimStart : 0
    this.stopSources()
    const when = this.ctx.currentTime + 0.025
    this.anchorTime = when
    this.anchorPosition = this.position
    this.tracks.forEach(t => {
      const source = this.ctx.createBufferSource()
      source.buffer = t.buffer
      source.playbackRate.setValueAtTime(this.playbackRate, when)
      if (this.isLooping) {
        source.loop = true
        source.loopStart = this.trimStart
        source.loopEnd = this.trimEnd
      }
      source.connect(t.gain)
      source.start(when, Math.min(this.position, Math.max(0, t.buffer.duration - 1 / t.buffer.sampleRate)))
      t.source = source
    })
    this.playing = true
  }
  pause() {
    this.position = this.currentTime
    this.playing = false
    this.stopSources()
  }
  async seek(seconds: number) {
    const wasPlaying = this.playing
    this.pause()
    this.position = Math.max(0, Math.min(this.duration, seconds))
    if (wasPlaying) await this.play()
  }
  async setRegion(start: number, end: number, looping: boolean) {
    const p = this.currentTime
    this.trimStart = Math.max(0, Math.min(start, this.duration))
    this.trimEnd = Math.max(this.trimStart, Math.min(end, this.duration))
    this.isLooping = looping && this.trimEnd > this.trimStart
    if (this.playing) {
      if (this.isLooping && (p < this.trimStart || p >= this.trimEnd)) {
        await this.seek(this.trimStart)
        return
      }
      this.anchorPosition = p
      this.anchorTime = Math.max(this.ctx.currentTime, this.anchorTime)
      this.tracks.forEach(t => {
        if (!t.source) return
        t.source.loopStart = this.trimStart
        t.source.loopEnd = this.trimEnd
        t.source.loop = this.isLooping
      })
    }
  }
  async setRate(rate: number) {
    const p = this.currentTime
    this.playbackRate = Math.max(0.5, Math.min(1.25, rate))
    if (this.playing) {
      this.anchorPosition = p
      this.anchorTime = Math.max(this.ctx.currentTime, this.anchorTime)
      this.tracks.forEach(t => t.source?.playbackRate.setValueAtTime(this.playbackRate, this.anchorTime))
    } else this.position = p
  }
  async setTranspose(semitones: number) {
    const clamped = Math.max(-12, Math.min(12, Math.round(semitones)))
    this.transposeSemitones = clamped
    if (this.workletReady) {
      try { await this.workletReady } catch { /* ignore */ }
    }
    const param = this.pitchNode?.parameters.get('semitones')
    if (param) {
      param.setTargetAtTime(clamped, this.ctx.currentTime, 0.02)
    }
  }
  setMix(controls: StemControl[]) {
    const anySolo = controls.some(c => c.solo)
    for (const c of controls) {
      const target = anySolo ? (c.solo ? c.volume : 0) : (c.muted ? 0 : c.volume)
      this.tracks.get(c.name)?.gain.gain.setTargetAtTime(target, this.ctx.currentTime, 0.015)
    }
  }
  dispose() {
    this.pause()
    this.tracks.forEach(t => t.gain.disconnect())
    this.tracks.clear()
    this.harmonicBus.disconnect()
    this.drumsBus.disconnect()
    this.pitchNode?.disconnect()
    void this.ctx.close()
  }
}
