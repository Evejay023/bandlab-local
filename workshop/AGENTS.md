# BandLab Local — Music Production Workshop Contract (`workshop/AGENTS.md`)

> Read this file first before modifying any code inside `c:\Dev\bandlab\workshop\`.
> This app is **100% isolated** from v1 Practice Studio (`c:\Dev\bandlab\backend` and `c:\Dev\bandlab\frontend`). Do NOT modify files outside `c:\Dev\bandlab\workshop\`.

## 1. Project Goal
A browser-based **Music Production Workshop / DAW** (port `5174`) where musicians can produce tracks from scratch with **ALL instruments** (Piano, Keys, Drums/808/909, Bass, Acoustic & Electric Guitars, Strings, Brass, Woodwinds, Synths, Pads, World/Mallets) and **ALL studio audio effects** (3-Band EQ, Filter, Distortion, Chorus, Delay, Reverb, Compressor, Limiter), sequence beats & melodies, play live on a virtual keyboard / QWERTY / drum pads, and export to `.wav`.

## 2. Folder Ownership (Avoid Merge Conflicts)
- `workshop/src/audio/` — Owned by **Antigravity** (Tone.js + `smplr` Audio Engine, Instrument Catalog, Effects Rack DSP, WAV Recorder/Exporter)
- `workshop/src/store/` — Owned by **Antigravity** (Starter demo presets, default FX settings, project JSON save/load helpers)
- `workshop/src/components/` & `workshop/src/App.tsx` & `workshop/src/main.tsx` & `workshop/src/style.css` — Owned by **ChatGPT Codex** (Dark Studio DAW UI)

## 3. Audio Engine API (Exact Imports for UI Components)

Import from `./audio/types`, `./audio/InstrumentCatalog`, `./audio/WorkshopAudioEngine`, and `./store/presets`:

### `InstrumentCatalog.ts`
- `INSTRUMENT_CATEGORIES`: ordered array of categories (`'Keyboards'`, `'Drums'`, `'Bass'`, `'Guitar'`, `'Strings'`, `'Brass'`, `'Woodwinds'`, `'Synths'`, `'Mallet & World'`)
- `INSTRUMENTS`: array of `InstrumentDef` (`{ id, name, category, kind: 'soundfont' | 'drum' | 'synth', smplrName, color, defaultOctave }`) — 55+ studio instruments!
- `DRUM_LANES`: 8 standard drum voices (`kick`, `snare`, `clap`, `hihat-closed`, `hihat-open`, `tom`, `rim`, `crash`) with display labels and colors.
- `getInstrumentById(id: string): InstrumentDef`

### `WorkshopAudioEngine.ts`
Singleton or class instance (`export const workshopEngine = new WorkshopAudioEngine()`):
- `async init(): Promise<void>` — unlocks `Tone.start()` / `AudioContext.resume()` on first user gesture.
- `async ensureTrackLoaded(track: WorkshopTrack): Promise<void>` — loads the `smplr` Soundfont / DrumMachine (or Tone synth fallback) and wires its per-track FX chain.
- `syncTracks(tracks: WorkshopTrack[], masterFx: MasterFX): void` — syncs all tracks (notes, drum steps, mute/solo/volume/pan, per-track FX, master FX) into the live audio engine without glitches.
- `setBpm(bpm: number): void`
- `setMetronome(enabled: boolean): void`
- `setStepCallback(cb: (step: number) => void): void` — fires on every 16th-note step (`0..63` for 4 bars, or `0..15` per bar) so Piano Roll & Drum Sequencer highlight the active playhead smoothly!
- `async play(): Promise<void>`
- `stop(): void`
- `triggerNote(track: WorkshopTrack, note: string, durationSec?: number, velocity?: number): void` — plays a live note immediately (for Virtual Keyboard, Piano Roll click preview, or QWERTY keys).
- `triggerDrum(track: WorkshopTrack, laneId: DrumLaneId, velocity?: number): void` — plays a live drum hit immediately (for Drum Pads & Sequencer clicks).
- `async exportLoopToWav(bars?: number): Promise<Blob>` — records the full master mix (with all instruments & FX) for `bars` bars (default 4) and returns a downloadable audio Blob (`audio/wav` or `audio/webm` fallback).
- `getMasterLevel(): number` — returns normalized `0..1` master peak meter level for real-time VU meters.

### `store/presets.ts`
- `DEFAULT_TRACK_FX`: clean default `TrackFX` object.
- `DEFAULT_MASTER_FX`: clean default `MasterFX` object.
- `STARTER_PROJECTS`: 3 ready-to-play demo projects (`"Lo-Fi Chill Beat"`, `"Neo-Soul Band Groove"`, `"Synthwave Anthem"`) so the user can hit Play immediately on load and hear Piano + Drums + Bass + Guitar/Synth with FX!
- `createBlankTrack(instrumentId: string): WorkshopTrack`

## 4. UI & Audio Rules
1. Always call `await workshopEngine.init()` inside the first Play / Pad / Key click handler (browser autoplay policy).
2. Keep the same dark, studio-grade purple/slate BandLab aesthetic as v1 Practice Studio (`http://localhost:5173`), running on port `5174`.
3. Include a quick link/badge in the header to switch to Practice Studio (`http://localhost:5173`).
4. Verify with `npm run build` (`tsc --noEmit && vite build`) before finishing.
