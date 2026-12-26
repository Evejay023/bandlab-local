import * as Tone from 'tone'
import { DrumMachine, Soundfont } from 'smplr'
import { DRUM_LANES, getInstrumentById } from './InstrumentCatalog'
import { MasterBus, TrackFXStrip } from './EffectsRackEngine'
import type { DrumLaneId, MasterFX, PianoNote, WorkshopTrack } from './types'

interface LoadedTrackRuntime {
  trackId: string
  instrumentId: string
  strip: TrackFXStrip
  soundfont?: Soundfont
  drumMachine?: DrumMachine
  synth?: Tone.PolySynth
  drumSynth?: {
    kick: Tone.MembraneSynth
    snare: Tone.NoiseSynth
    clap: Tone.NoiseSynth
    hihat: Tone.MetalSynth
    tom: Tone.MembraneSynth
    rim: Tone.MembraneSynth
    crash: Tone.MetalSynth
  }
  loaded: boolean
  loadingPromise?: Promise<void>
}

function encodeWavFromAudioBuffer(buffer: AudioBuffer): Blob {
  const numChannels = Math.min(2, buffer.numberOfChannels)
  const sampleRate = buffer.sampleRate
  const numFrames = buffer.length
  const bytesPerSample = 2
  const blockAlign = numChannels * bytesPerSample
  const dataSize = numFrames * blockAlign
  const arrayBuffer = new ArrayBuffer(44 + dataSize)
  const view = new DataView(arrayBuffer)

  const writeStr = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i))
  }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + dataSize, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, numChannels, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * blockAlign, true)
  view.setUint16(32, blockAlign, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, dataSize, true)

  const channels = Array.from({ length: numChannels }, (_, c) => buffer.getChannelData(c))
  let offset = 44
  for (let i = 0; i < numFrames; i++) {
    for (let c = 0; c < numChannels; c++) {
      const sample = Math.max(-1, Math.min(1, channels[c][i]))
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
      offset += 2
    }
  }
  return new Blob([arrayBuffer], { type: 'audio/wav' })
}

export class WorkshopAudioEngine {
  private master: MasterBus | null = null
  private runtimes = new Map<string, LoadedTrackRuntime>()
  private tracks: WorkshopTrack[] = []
  private notesByTrackStep = new Map<string, Map<number, PianoNote[]>>()
  private stepListeners = new Set<(step: number) => void>()
  private metronomeEnabled = false
  private metroSynth: Tone.MembraneSynth | null = null
  private seqEventId: number | null = null
  private currentStep = 0
  private totalSteps = 64
  private initialized = false
  private playing = false

  async init(): Promise<void> {
    await Tone.start()
    Tone.getContext().lookAhead = 0.06
    const rawCtx = Tone.getContext().rawContext as AudioContext
    if (rawCtx.state === 'suspended') {
      await rawCtx.resume()
    }
    if (!this.master) {
      this.master = new MasterBus()
    }
    if (!this.metroSynth) {
      this.metroSynth = new Tone.MembraneSynth({
        pitchDecay: 0.01,
        octaves: 2,
        envelope: { attack: 0.001, decay: 0.05, sustain: 0, release: 0.02 },
      }).connect(this.master.input)
      this.metroSynth.volume.value = -10
    }
    this.initialized = true
  }

  private getRawContext(): AudioContext {
    return Tone.getContext().rawContext as AudioContext
  }

  private createFallbackSynth(preset: string, strip: TrackFXStrip): Tone.PolySynth {
    if (preset === 'sub_bass') {
      return new Tone.PolySynth(Tone.Synth, {
        oscillator: { type: 'triangle' },
        envelope: { attack: 0.01, decay: 0.25, sustain: 0.6, release: 0.35 },
      }).connect(strip.input)
    }
    if (preset === 'fm_bell') {
      return new Tone.PolySynth(Tone.FMSynth, {
        harmonicity: 3.5,
        modulationIndex: 10,
        envelope: { attack: 0.005, decay: 0.4, sustain: 0.15, release: 0.8 },
      }).connect(strip.input)
    }
    return new Tone.PolySynth(Tone.Synth, {
      oscillator: { type: 'sawtooth' },
      envelope: { attack: 0.02, decay: 0.2, sustain: 0.45, release: 0.4 },
    }).connect(strip.input)
  }

  private createDrumFallback(strip: TrackFXStrip) {
    return {
      kick: new Tone.MembraneSynth({ pitchDecay: 0.05, octaves: 6, envelope: { attack: 0.001, decay: 0.32, sustain: 0, release: 0.1 } }).connect(strip.input),
      snare: new Tone.NoiseSynth({ noise: { type: 'white' }, envelope: { attack: 0.002, decay: 0.18, sustain: 0 } }).connect(strip.input),
      clap: new Tone.NoiseSynth({ noise: { type: 'pink' }, envelope: { attack: 0.005, decay: 0.14, sustain: 0 } }).connect(strip.input),
      hihat: new Tone.MetalSynth({ envelope: { attack: 0.001, decay: 0.07, release: 0.02 }, harmonicity: 5.1, modulationIndex: 32, resonance: 4000, octaves: 1.5 }).connect(strip.input),
      tom: new Tone.MembraneSynth({ pitchDecay: 0.04, octaves: 3, envelope: { attack: 0.002, decay: 0.22, sustain: 0 } }).connect(strip.input),
      rim: new Tone.MembraneSynth({ pitchDecay: 0.005, octaves: 2, envelope: { attack: 0.001, decay: 0.04, sustain: 0 } }).connect(strip.input),
      crash: new Tone.MetalSynth({ envelope: { attack: 0.002, decay: 0.65, release: 0.2 }, harmonicity: 4.5, modulationIndex: 40, resonance: 3200, octaves: 1.5 }).connect(strip.input),
    }
  }

  async ensureTrackLoaded(track: WorkshopTrack): Promise<void> {
    if (!this.initialized) await this.init()
    if (!this.master) return

    const existing = this.runtimes.get(track.id)
    if (existing && existing.instrumentId === track.instrumentId) {
      if (existing.loadingPromise) await existing.loadingPromise
      return
    }
    if (existing) {
      this.disposeRuntime(existing)
      this.runtimes.delete(track.id)
    }

    const inst = getInstrumentById(track.instrumentId)
    const strip = new TrackFXStrip(this.master)
    strip.applyFX(track.fx)

    const runtime: LoadedTrackRuntime = {
      trackId: track.id,
      instrumentId: track.instrumentId,
      strip,
      loaded: false,
    }
    this.runtimes.set(track.id, runtime)

    const rawCtx = this.getRawContext()
    if (inst.kind === 'synth') {
      runtime.synth = this.createFallbackSynth(inst.smplrName, strip)
      runtime.loaded = true
      return
    }

    if (inst.kind === 'drum') {
      runtime.drumSynth = this.createDrumFallback(strip)
      runtime.loadingPromise = (async () => {
        try {
          const dm = new DrumMachine(rawCtx, {
            instrument: inst.smplrName,
            destination: strip.rawInputNode,
          })
          runtime.drumMachine = dm
          await dm.load
        } catch {
          runtime.drumMachine = undefined
        } finally {
          runtime.loaded = true
          runtime.loadingPromise = undefined
        }
      })()
      await runtime.loadingPromise
      return
    }

    runtime.synth = this.createFallbackSynth('analog_poly', strip)
    runtime.loadingPromise = (async () => {
      try {
        const sf = new Soundfont(rawCtx, {
          instrument: inst.smplrName,
          destination: strip.rawInputNode,
        })
        runtime.soundfont = sf
        await sf.load
      } catch {
        runtime.soundfont = undefined
      } finally {
        runtime.loaded = true
        runtime.loadingPromise = undefined
      }
    })()
    await runtime.loadingPromise
  }

  private disposeRuntime(rt: LoadedTrackRuntime) {
    try { rt.soundfont?.stop() } catch { /* ignore */ }
    try { rt.drumMachine?.stop({}) } catch { /* ignore */ }
    rt.synth?.dispose()
    if (rt.drumSynth) {
      Object.values(rt.drumSynth).forEach(node => node.dispose())
    }
    rt.strip.dispose()
  }

  syncTracks(tracks: WorkshopTrack[], masterFx: MasterFX) {
    this.tracks = tracks
    if (this.master) {
      this.master.applyMasterFX(masterFx)
    }

    // Pre-index notes by step for O(1) audio callback lookups
    this.notesByTrackStep.clear()
    for (const track of tracks) {
      const stepMap = new Map<number, PianoNote[]>()
      for (const n of track.notes) {
        const arr = stepMap.get(n.step)
        if (arr) arr.push(n)
        else stepMap.set(n.step, [n])
      }
      this.notesByTrackStep.set(track.id, stepMap)
    }

    const activeIds = new Set(tracks.map(t => t.id))
    for (const [id, rt] of this.runtimes.entries()) {
      if (!activeIds.has(id)) {
        this.disposeRuntime(rt)
        this.runtimes.delete(id)
      }
    }

    const anySolo = tracks.some(t => t.solo)
    for (const track of tracks) {
      const rt = this.runtimes.get(track.id)
      if (!rt || rt.instrumentId !== track.instrumentId) {
        if (this.initialized) void this.ensureTrackLoaded(track)
        continue
      }
      const audible = anySolo ? track.solo : !track.muted
      rt.strip.applyFX(track.fx)
      rt.strip.applyMix(track.volume, track.pan, audible)
    }
  }

  setBpm(bpm: number) {
    Tone.getTransport().bpm.value = Math.max(50, Math.min(200, bpm))
  }

  setBars(bars: number) {
    this.totalSteps = Math.max(1, Math.min(8, bars)) * 16
  }

  setMetronome(enabled: boolean) {
    this.metronomeEnabled = enabled
  }

  setStepCallback(cb: ((step: number) => void) | null) {
    this.stepListeners.clear()
    if (cb) this.stepListeners.add(cb)
  }

  subscribeStep(cb: (step: number) => void): () => void {
    this.stepListeners.add(cb)
    return () => { this.stepListeners.delete(cb) }
  }

  get isPlaying() {
    return this.playing
  }

  private triggerDrumInternal(rt: LoadedTrackRuntime, laneId: DrumLaneId, time: number, velocity = 0.85) {
    if (rt.drumMachine && rt.loaded) {
      const laneDef = DRUM_LANES.find(l => l.id === laneId)
      const available = rt.drumMachine.getGroupNames?.() ?? []
      const match = laneDef?.sampleAliases.find(a =>
        available.some(g => g.toLowerCase().includes(a.toLowerCase())),
      )
      const sampleName = match
        ? available.find(g => g.toLowerCase().includes(match.toLowerCase()))!
        : (laneDef?.sampleAliases[0] ?? 'kick')
      try {
        rt.drumMachine.start({ note: sampleName, time, velocity: Math.round(velocity * 127) })
        return
      } catch {
        // fallback below
      }
    }
    const ds = rt.drumSynth
    if (!ds) return
    if (laneId === 'kick') ds.kick.triggerAttackRelease('C1', '8n', time, velocity)
    else if (laneId === 'snare') ds.snare.triggerAttackRelease('16n', time, velocity * 0.8)
    else if (laneId === 'clap') ds.clap.triggerAttackRelease('16n', time, velocity * 0.75)
    else if (laneId === 'hihat-closed') ds.hihat.triggerAttackRelease('32n', time, velocity * 0.45)
    else if (laneId === 'hihat-open') ds.hihat.triggerAttackRelease('8n', time, velocity * 0.5)
    else if (laneId === 'tom') ds.tom.triggerAttackRelease('G2', '8n', time, velocity * 0.85)
    else if (laneId === 'rim') ds.rim.triggerAttackRelease('E4', '32n', time, velocity * 0.7)
    else if (laneId === 'crash') ds.crash.triggerAttackRelease('2n', time, velocity * 0.45)
  }

  private triggerNoteInternal(
    rt: LoadedTrackRuntime,
    note: string,
    time: number,
    durationSec: number,
    velocity = 0.85,
  ) {
    if (rt.soundfont && rt.loaded) {
      rt.soundfont.start({
        note,
        time,
        duration: durationSec,
        velocity: Math.round(velocity * 127),
      })
      return
    }
    rt.synth?.triggerAttackRelease(note, durationSec, time, velocity)
  }

  async triggerNote(track: WorkshopTrack, note: string, durationSec = 0.35, velocity = 0.85) {
    await this.ensureTrackLoaded(track)
    const rt = this.runtimes.get(track.id)
    if (!rt) return
    this.triggerNoteInternal(rt, note, Tone.now(), durationSec, velocity)
  }

  async triggerDrum(track: WorkshopTrack, laneId: DrumLaneId, velocity = 0.9) {
    await this.ensureTrackLoaded(track)
    const rt = this.runtimes.get(track.id)
    if (!rt) return
    this.triggerDrumInternal(rt, laneId, Tone.now(), velocity)
  }

  async play(): Promise<void> {
    await this.init()
    await Promise.all(this.tracks.map(t => this.ensureTrackLoaded(t)))
    if (this.master) {
      const anySolo = this.tracks.some(t => t.solo)
      for (const track of this.tracks) {
        const rt = this.runtimes.get(track.id)
        if (!rt) continue
        rt.strip.applyFX(track.fx)
        rt.strip.applyMix(track.volume, track.pan, anySolo ? track.solo : !track.muted)
      }
    }

    const transport = Tone.getTransport()
    if (this.seqEventId !== null) {
      transport.clear(this.seqEventId)
      this.seqEventId = null
    }
    this.currentStep = 0

    this.seqEventId = transport.scheduleRepeat((time) => {
      const step = this.currentStep
      const stepDur = Tone.Time('16n').toSeconds()

      if (this.metronomeEnabled && step % 4 === 0 && this.metroSynth) {
        this.metroSynth.triggerAttackRelease(step % 16 === 0 ? 'G5' : 'C5', '32n', time, 0.45)
      }

      const anySolo = this.tracks.some(t => t.solo)
      for (const track of this.tracks) {
        const audible = anySolo ? track.solo : !track.muted
        if (!audible) continue
        const rt = this.runtimes.get(track.id)
        if (!rt) continue
        const inst = getInstrumentById(track.instrumentId)

        if (inst.kind === 'drum') {
          const drumStep = step % 16
          for (const lane of DRUM_LANES) {
            if (track.drumPattern[lane.id]?.[drumStep]) {
              this.triggerDrumInternal(rt, lane.id, time, 0.9)
            }
          }
        } else {
          const stepNotes = this.notesByTrackStep.get(track.id)?.get(step)
          if (stepNotes) {
            for (const n of stepNotes) {
              this.triggerNoteInternal(rt, n.note, time, Math.max(0.08, n.durationSteps * stepDur), n.velocity)
            }
          }
        }
      }

      Tone.getDraw().schedule(() => {
        this.stepListeners.forEach(cb => cb(step))
      }, time)

      this.currentStep = (step + 1) % this.totalSteps
    }, '16n')

    transport.start('+0.05')
    this.playing = true
  }

  stop() {
    const transport = Tone.getTransport()
    transport.stop()
    if (this.seqEventId !== null) {
      transport.clear(this.seqEventId)
      this.seqEventId = null
    }
    this.currentStep = 0
    this.playing = false
    this.stepListeners.forEach(cb => cb(0))
  }

  getMasterLevel(): number {
    return this.master ? this.master.getLevel() : 0
  }

  async exportLoopToWav(bars = 4): Promise<Blob> {
    await this.init()
    if (!this.master) throw new Error('Audio engine not initialized')
    this.stop()
    this.setBars(bars)

    const recorder = new Tone.Recorder()
    this.master.volume.connect(recorder)
    try {
      const bpm = Tone.getTransport().bpm.value
      const loopDurationMs = (bars * 4 * 60 * 1000) / bpm + 600

      await recorder.start()
      await this.play()
      await new Promise(resolve => window.setTimeout(resolve, loopDurationMs))
      this.stop()

      const rawBlob = await recorder.stop()
      try {
        const arrayBuf = await rawBlob.arrayBuffer()
        const decoded = await this.getRawContext().decodeAudioData(arrayBuf)
        return encodeWavFromAudioBuffer(decoded)
      } catch {
        return rawBlob
      }
    } finally {
      this.master.volume.disconnect(recorder)
      recorder.dispose()
    }
  }
}

export const workshopEngine = new WorkshopAudioEngine()
