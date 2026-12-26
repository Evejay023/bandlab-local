import * as Tone from 'tone'
import type { MasterFX, TrackFX } from './types'

export class MasterBus {
  readonly input: Tone.Gain
  readonly reverbSend: Tone.Gain
  readonly delaySend: Tone.Gain
  readonly sharedReverb: Tone.Freeverb
  readonly sharedDelay: Tone.FeedbackDelay
  readonly eq: Tone.EQ3
  readonly compressor: Tone.Compressor
  readonly limiter: Tone.Limiter
  readonly volume: Tone.Gain
  readonly meter: Tone.Meter

  constructor() {
    this.input = new Tone.Gain(0.85)
    // Shared studio aux sends (like a real mixing console) — eliminates 4x duplicate Freeverb/Delay CPU load!
    this.reverbSend = new Tone.Gain(1)
    this.delaySend = new Tone.Gain(1)
    this.sharedReverb = new Tone.Freeverb({ roomSize: 0.62, dampening: 3400, wet: 1 })
    this.sharedDelay = new Tone.FeedbackDelay({ delayTime: '8n', feedback: 0.32, wet: 1 })

    this.eq = new Tone.EQ3({ low: 0, mid: 0, high: 0 })
    this.compressor = new Tone.Compressor({ threshold: -14, ratio: 3 })
    this.limiter = new Tone.Limiter(-1)
    this.volume = new Tone.Gain(1)
    this.meter = new Tone.Meter({ smoothing: 0.75 })

    this.reverbSend.chain(this.sharedReverb, this.input)
    this.delaySend.chain(this.sharedDelay, this.input)

    this.input.chain(
      this.eq,
      this.compressor,
      this.limiter,
      this.volume,
      Tone.getDestination(),
    )
    this.volume.connect(this.meter)
  }

  applyMasterFX(fx: MasterFX) {
    this.eq.low.value = fx.eqLow
    this.eq.mid.value = fx.eqMid
    this.eq.high.value = fx.eqHigh
    this.sharedReverb.roomSize.value = Math.max(0.25, Math.min(0.92, 0.45 + fx.reverbWet * 0.55))
    this.compressor.threshold.value = Math.max(-36, Math.min(0, fx.compThreshold))
    this.limiter.threshold.value = Math.max(-12, Math.min(-0.5, fx.limiterDb))
    this.volume.gain.rampTo(Math.max(0, Math.min(1.5, fx.volume)), 0.02)
  }

  getLevel(): number {
    const val = this.meter.getValue()
    const db = Array.isArray(val) ? Math.max(...val) : val
    if (!Number.isFinite(db) || db <= -60) return 0
    return Math.max(0, Math.min(1, (db + 60) / 60))
  }
}

export class TrackFXStrip {
  readonly input: Tone.Gain
  readonly eq: Tone.EQ3
  readonly filter: Tone.Filter
  readonly distortion: Tone.Distortion
  readonly panVol: Tone.PanVol
  readonly output: Tone.Gain
  readonly reverbSendGain: Tone.Gain
  readonly delaySendGain: Tone.Gain
  private readonly master: MasterBus
  private lastFxKey = ''
  private lastMixKey = ''

  constructor(master: MasterBus) {
    this.master = master
    this.input = new Tone.Gain(1)
    this.eq = new Tone.EQ3({ low: 0, mid: 0, high: 0 })
    this.filter = new Tone.Filter({ type: 'lowpass', frequency: 18000, Q: 0.7 })
    // oversample: 'none' keeps CPU ultra-low while still giving warm saturation/drive
    this.distortion = new Tone.Distortion({ distortion: 0.35, wet: 0, oversample: 'none' })
    this.panVol = new Tone.PanVol(0, 0)
    this.output = new Tone.Gain(1)
    this.reverbSendGain = new Tone.Gain(0)
    this.delaySendGain = new Tone.Gain(0)

    this.input.chain(
      this.eq,
      this.filter,
      this.distortion,
      this.panVol,
      this.output,
      master.input,
    )
    this.output.connect(this.reverbSendGain)
    this.reverbSendGain.connect(master.reverbSend)
    this.output.connect(this.delaySendGain)
    this.delaySendGain.connect(master.delaySend)
  }

  get rawInputNode(): AudioNode {
    return this.input.input as unknown as AudioNode
  }

  applyFX(fx: TrackFX) {
    const key = `${fx.bypass}|${fx.eqLow}|${fx.eqMid}|${fx.eqHigh}|${fx.filterFreq}|${fx.filterQ}|${fx.distortion}|${fx.chorus}|${fx.delayWet}|${fx.delayTime}|${fx.delayFeedback}|${fx.reverbWet}|${fx.reverbDecay}|${fx.compThreshold}`
    if (key === this.lastFxKey) return
    this.lastFxKey = key

    if (fx.bypass) {
      this.eq.low.value = 0
      this.eq.mid.value = 0
      this.eq.high.value = 0
      this.filter.frequency.value = 18000
      this.filter.Q.value = 0.7
      this.distortion.wet.value = 0
      this.reverbSendGain.gain.value = 0
      this.delaySendGain.gain.value = 0
      return
    }
    this.eq.low.value = fx.eqLow
    this.eq.mid.value = fx.eqMid
    this.eq.high.value = fx.eqHigh
    this.filter.frequency.rampTo(Math.max(120, Math.min(18000, fx.filterFreq)), 0.03)
    this.filter.Q.value = Math.max(0.5, Math.min(12, fx.filterQ))
    this.distortion.distortion = Math.min(1, fx.distortion * 0.9 + 0.1)
    this.distortion.wet.rampTo(Math.max(0, Math.min(1, fx.distortion)), 0.03)

    // Blend chorus warmth subtly into reverb/delay aux send for zero extra LFO CPU overhead
    const revAmount = Math.max(0, Math.min(1, fx.reverbWet + fx.chorus * 0.25))
    this.reverbSendGain.gain.rampTo(revAmount * 0.75, 0.03)
    this.delaySendGain.gain.rampTo(Math.max(0, Math.min(1, fx.delayWet)) * 0.65, 0.03)
    if (fx.delayWet > 0.01) {
      this.master.sharedDelay.delayTime.value = fx.delayTime
      this.master.sharedDelay.feedback.value = Math.max(0, Math.min(0.82, fx.delayFeedback))
    }
  }

  applyMix(volume: number, pan: number, audible: boolean) {
    const key = `${volume.toFixed(2)}|${pan.toFixed(2)}|${audible ? 1 : 0}`
    if (key === this.lastMixKey) return
    this.lastMixKey = key

    this.panVol.pan.rampTo(Math.max(-1, Math.min(1, pan)), 0.02)
    const targetGain = audible ? Math.max(0, Math.min(1.5, volume)) : 0
    this.output.gain.rampTo(targetGain, 0.02)
  }

  dispose() {
    this.input.dispose()
    this.eq.dispose()
    this.filter.dispose()
    this.distortion.dispose()
    this.panVol.dispose()
    this.output.dispose()
    this.reverbSendGain.dispose()
    this.delaySendGain.dispose()
  }
}
