/**
 * BandLab Local — Real-Time Tempo-Preserving Stereo Pitch Shifter (AudioWorkletProcessor).
 * Uses Hann-windowed dual-tap fractional delay overlap-add (constant-power crossfade)
 * so transposing (-12..+12 semitones) shifts pitch immediately while preserving exact BPM.
 */
class PitchShiftProcessor extends AudioWorkletProcessor {
  static get parameterDescriptors() {
    return [
      {
        name: 'semitones',
        defaultValue: 0,
        minValue: -12,
        maxValue: 12,
        automationRate: 'k-rate',
      },
    ]
  }

  constructor() {
    super()
    this.bufSize = 8192
    this.mask = this.bufSize - 1
    this.grainLen = 2048 // ~46 ms at 44.1 kHz
    this.buffers = [new Float32Array(this.bufSize), new Float32Array(this.bufSize)]
    this.writeIdx = 0
    this.phase = 0
  }

  readInterp(buf, delaySamples) {
    const pos = this.writeIdx - delaySamples
    const i0 = Math.floor(pos) & this.mask
    const frac = pos - Math.floor(pos)
    const i1 = (i0 + 1) & this.mask
    return buf[i0] + frac * (buf[i1] - buf[i0])
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0]
    const output = outputs[0]
    if (!input || !input.length || !output || !output.length) return true

    const semi = parameters.semitones[0] || 0
    const chCount = Math.min(input.length, output.length, 2)
    const blockLen = output[0].length

    // Zero-latency bit-exact passthrough when transpose === 0
    if (Math.abs(semi) < 0.001) {
      for (let c = 0; c < chCount; c++) {
        const inp = input[c]
        const out = output[c]
        const ring = this.buffers[c]
        let w = this.writeIdx
        for (let i = 0; i < blockLen; i++) {
          const s = inp ? inp[i] : 0
          ring[w] = s
          out[i] = s
          w = (w + 1) & this.mask
        }
      }
      this.writeIdx = (this.writeIdx + blockLen) & this.mask
      return true
    }

    const pitchRatio = Math.pow(2, semi / 12)
    const phaseInc = (1 - pitchRatio) / this.grainLen

    for (let i = 0; i < blockLen; i++) {
      // Write current stereo sample into ring buffers
      for (let c = 0; c < chCount; c++) {
        this.buffers[c][this.writeIdx] = input[c] ? input[c][i] : 0
      }

      // Two Hann-windowed taps half a cycle apart -> wA + wB === 1.0 always
      let pA = this.phase
      let pB = pA + 0.5
      if (pB >= 1) pB -= 1

      const sinA = Math.sin(Math.PI * pA)
      const sinB = Math.sin(Math.PI * pB)
      const wA = sinA * sinA
      const wB = sinB * sinB

      const dA = 24 + pA * this.grainLen
      const dB = 24 + pB * this.grainLen

      for (let c = 0; c < chCount; c++) {
        const ring = this.buffers[c]
        output[c][i] = this.readInterp(ring, dA) * wA + this.readInterp(ring, dB) * wB
      }

      this.writeIdx = (this.writeIdx + 1) & this.mask
      this.phase += phaseInc
      if (this.phase >= 1) this.phase -= 1
      else if (this.phase < 0) this.phase += 1
    }

    // Copy mono to right channel if input had 1 channel & output has 2
    if (chCount === 1 && output.length > 1) {
      output[1].set(output[0])
    }

    return true
  }
}

registerProcessor('pitch-shift-processor', PitchShiftProcessor)
