import { useCallback, useEffect, useRef, useState } from 'react'
import { Activity, ArrowUpRight, AudioLines, Download, FolderOpen, Play, Save, Square, Timer, Waves } from 'lucide-react'
import { workshopEngine } from './audio/WorkshopAudioEngine'
import { getInstrumentById, INSTRUMENTS } from './audio/InstrumentCatalog'
import type { WorkshopProject, WorkshopTrack } from './audio/types'
import { createBlankTrack, DEFAULT_MASTER_FX, DEFAULT_TRACK_FX, STARTER_PROJECTS } from './store/presets'
import { InstrumentBrowser, TrackSidebar } from './components/TrackSidebar'
import { Sequencer } from './components/Sequencer'
import { EffectsRack } from './components/EffectsRack'
import { LiveKeys } from './components/LiveKeys'
import { syncSession, prepareAudio } from './components/audioSession'

const clone = <T,>(v: T): T => structuredClone(v)
function MasterMeter() {
  const [level, setLevel] = useState(0)
  useEffect(() => {
    let id = 0, last = 0
    const tick = (time: number) => {
      if (time - last > 65) { setLevel(workshopEngine.getMasterLevel()); last = time }
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(id)
  }, [])
  return <div className="master-meter"><div><Activity size={14}/> MASTER</div><div className="meter-track"><i style={{ width: Math.min(100, level * 100) + '%' }}/></div></div>
}
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a'); a.href = url; a.download = name; a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
function validateProject(raw: unknown): WorkshopProject {
  if (!raw || typeof raw !== 'object') throw new Error('Invalid project file.')
  const p = raw as WorkshopProject
  if (typeof p.name !== 'string' || !Array.isArray(p.tracks) || !Number.isFinite(p.bpm) || !Number.isInteger(p.bars) || p.bars < 1 || p.bars > 8 || p.bpm < 50 || p.bpm > 200)
    throw new Error('Invalid project settings.')
  const ids = new Set<string>()
  for (const t of p.tracks) {
    if (!t || typeof t.id !== 'string' || ids.has(t.id) || !INSTRUMENTS.some(i => i.id === t.instrumentId) || !Array.isArray(t.notes) || !t.drumPattern)
      throw new Error('Invalid track data.')
    ids.add(t.id)
    const blank = createBlankTrack(t.instrumentId)
    for (const lane of Object.keys(blank.drumPattern) as (keyof typeof blank.drumPattern)[])
      if (!Array.isArray(t.drumPattern[lane]) || t.drumPattern[lane].length !== 16) throw new Error('Invalid drum pattern.')
    if (t.notes.some(n => typeof n.note !== 'string' || !/^[A-G]#?[0-8]$/.test(n.note) || !Number.isInteger(n.step) || n.step < 0 || n.step >= p.bars * 16 || !Number.isFinite(n.durationSteps) || !Number.isFinite(n.velocity)))
      throw new Error('Invalid note data.')
    t.name = typeof t.name === 'string' ? t.name : blank.name
    t.color = /^#[0-9a-f]{6}$/i.test(t.color) ? t.color : blank.color
    t.volume = Math.max(0, Math.min(1.5, Number.isFinite(t.volume) ? t.volume : 0.9))
    t.pan = Math.max(-1, Math.min(1, Number.isFinite(t.pan) ? t.pan : 0))
    t.fx = { ...DEFAULT_TRACK_FX, ...t.fx }
  }
  return { ...p, masterFx: { ...DEFAULT_MASTER_FX, ...p.masterFx } }
}
export default function App() {
  const [project, setProject] = useState(() => clone(STARTER_PROJECTS[0]))
  const [selected, setSelected] = useState(STARTER_PROJECTS[0].tracks[0].id)
  const [playing, setPlaying] = useState(false)
  const [metronome, setMetronome] = useState(false)
  const [browser, setBrowser] = useState<{ replace?: string } | null>(null)
  const [exporting, setExporting] = useState(false)
  const [starting, setStarting] = useState(false)
  const [message, setMessage] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const projectRef = useRef(project); projectRef.current = project
  const selectedTrack = project.tracks.find(t => t.id === selected)
  useEffect(() => {
    syncSession(project, metronome)
  }, [project, metronome])
  useEffect(() => {
    return () => { workshopEngine.stop() }
  }, [])
  const startStop = useCallback(async () => {
    if (exporting || starting) return
    if (workshopEngine.isPlaying) { workshopEngine.stop(); setPlaying(false); return }
    setStarting(true); setMessage('')
    try {
      await prepareAudio()
      const p = projectRef.current
      workshopEngine.syncTracks(p.tracks, p.masterFx)
      workshopEngine.setBpm(p.bpm); workshopEngine.setBars(p.bars); workshopEngine.setMetronome(metronome)
      await workshopEngine.play(); setPlaying(true)
    } catch (e) { setMessage(e instanceof Error ? e.message : 'Playback failed') }
    finally { setStarting(false) }
  }, [exporting, starting, metronome])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && browser) { setBrowser(null); return }
      if (e.code !== 'Space' || e.repeat || browser || (e.target as HTMLElement).closest('input, select, textarea, button, [contenteditable], [role="dialog"]')) return
      e.preventDefault(); void startStop()
    }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [startStop, browser])

  // BandLab Cross-App AI Copilot Bridge (Production Workshop :5174)
  useEffect(() => {
    ;(window as unknown as Record<string, unknown>).BANDLAB_APP_BRIDGE = {
      app: 'workshop',
      async execute(cmd: { action: string; payload?: Record<string, unknown> }) {
        const p = cmd.payload || {}
        if (cmd.action === 'workshop_generate_track' && p.project) {
          try {
            const valid = validateProject(p.project)
            replaceProject(valid)
            setMessage(`✨ AI Composed: ${valid.name} (${valid.bpm} BPM)`)
            if (p.autoplay) {
              setTimeout(() => { void startStop() }, 250)
            }
          } catch (err) {
            setMessage(err instanceof Error ? err.message : 'AI project validation failed')
          }
        } else if (cmd.action === 'workshop_add_instrument' && typeof p.instrumentId === 'string') {
          const created = createBlankTrack(p.instrumentId)
          setProject(cur => ({ ...cur, tracks: [...cur.tracks, created] }))
          setSelected(created.id)
          setMessage(`✨ AI Added Track: ${created.name}`)
        } else if (cmd.action === 'workshop_set_bpm' && typeof p.bpm === 'number') {
          const nextBpm = Math.max(50, Math.min(200, Math.round(p.bpm)))
          setProject(cur => ({ ...cur, bpm: nextBpm }))
          workshopEngine.setBpm(nextBpm)
          setMessage(`✨ AI Set Tempo: ${nextBpm} BPM`)
        } else if (cmd.action === 'workshop_fx' && selectedTrack) {
          updateTrack(selectedTrack.id, { fx: { ...selectedTrack.fx, ...(p as Partial<WorkshopTrack['fx']>) } })
          setMessage(`✨ AI Updated FX on ${selectedTrack.name}`)
        } else if (cmd.action === 'workshop_playback') {
          if (p.cmd === 'metronome') setMetronome(m => !m)
          else if (p.cmd === 'stop') { workshopEngine.stop(); setPlaying(false) }
          else if (p.cmd === 'play' && !workshopEngine.isPlaying) { void startStop() }
        }
      },
    }
  })
  function updateTrack(id: string, patch: Partial<WorkshopTrack>) {
    setProject(p => ({ ...p, tracks: p.tracks.map(t => t.id === id ? { ...t, ...patch } : t) }))
  }
  function replaceProject(p: WorkshopProject) {
    workshopEngine.stop(); setPlaying(false)
    setProject(clone(p)); setSelected(p.tracks[0]?.id ?? ''); setMessage('')
  }
  function pickInstrument(id: string) {
    const inst = getInstrumentById(id)
    if (browser?.replace) {
      const track = project.tracks.find(t => t.id === browser.replace)
      if (track) {
        const wasDrum = getInstrumentById(track.instrumentId).kind === 'drum'
        const isDrum = inst.kind === 'drum'
        const blank = createBlankTrack(id)
        updateTrack(track.id, { instrumentId: id, name: inst.name, color: inst.color,
          ...(wasDrum !== isDrum ? { notes: blank.notes, drumPattern: blank.drumPattern } : {}) })
        setSelected(track.id)
      }
    } else {
      const track = createBlankTrack(id)
      setProject(p => ({ ...p, tracks: [...p.tracks, track] })); setSelected(track.id)
    }
    setBrowser(null)
  }
  function deleteTrack(id: string) {
    const next = project.tracks.filter(t => t.id !== id)
    setProject(p => ({ ...p, tracks: p.tracks.filter(t => t.id !== id) }))
    if (selected === id) setSelected(next[0]?.id ?? '')
  }
  async function exportWav() {
    setExporting(true); setPlaying(false); setMessage('')
    try {
      await prepareAudio()
      workshopEngine.syncTracks(project.tracks, project.masterFx)
      workshopEngine.setBpm(project.bpm)
      const blob = await workshopEngine.exportLoopToWav(project.bars)
      const ext = blob.type.includes('wav') ? 'wav' : 'webm'
      download(blob, project.name + '.' + ext)
      if (ext !== 'wav') setMessage('The recorder returned WebM audio on this browser.')
    } catch (e) { setMessage(e instanceof Error ? e.message : 'Export failed') }
    finally { setExporting(false) }
  }
  return <div className="workshop-app">
    <header className="topbar">
      <div className="brand"><div className="brand-icon"><AudioLines size={24}/></div><div><strong>BandLab <span>Local</span></strong><small>PRODUCTION WORKSHOP</small></div></div>
      <div className="top-actions"><a className="outline-button" href="http://localhost:5173"><ArrowUpRight size={16}/> Practice Studio</a>
        <button className="outline-button" onClick={() => download(new Blob([JSON.stringify(project, null, 2)], { type: 'application/json' }), project.name + '.json')}><Save size={16}/> Save</button>
        <button className="outline-button" onClick={() => file.current?.click()}><FolderOpen size={16}/> Load</button>
        <input hidden type="file" accept=".json,application/json" ref={file} onChange={async e => {
          const f = e.target.files?.[0]; if (!f) return
          try { replaceProject(validateProject(JSON.parse(await f.text()))) } catch (err) { setMessage(err instanceof Error ? err.message : 'Could not load project') }
          e.target.value = ''
        }}/>
        <button className="export-button" disabled={exporting || starting} onClick={() => void exportWav()}><Download size={16}/>{exporting ? 'Rendering…' : 'Export WAV'}</button>
      </div>
    </header>
    <div className="transport-bar">
      <div className="project-select"><span className="kicker">PROJECT</span><select aria-label="Starter project" value={STARTER_PROJECTS.some(p => p.id === project.id) ? project.id : ''} disabled={exporting || starting}
        onChange={e => { const p = STARTER_PROJECTS.find(p => p.id === e.target.value); if (p) replaceProject(p) }}>
        {!STARTER_PROJECTS.some(p => p.id === project.id) && <option value="">{project.name}</option>}
        {STARTER_PROJECTS.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select></div>
      <div className="transport-divider"/>
      <button className="transport-play" disabled={starting || exporting} onClick={() => void startStop()}>{playing ? <Square size={16} fill="currentColor"/> : <Play size={17} fill="currentColor"/>}{playing ? 'Stop' : starting ? 'Loading…' : 'Play'}</button>
      <label className="bpm-control"><input aria-label="BPM" type="number" min="50" max="200" value={project.bpm} onChange={e => { const n = +e.target.value; if (n >= 50 && n <= 200) setProject(p => ({ ...p, bpm: n })) }}/><span>BPM</span></label>
      <label className="bars-control"><select aria-label="Project bars" value={project.bars} disabled={playing || exporting} onChange={e => {
        const bars = +e.target.value; setProject(p => ({ ...p, bars, tracks: p.tracks.map(t => ({ ...t, notes: t.notes.filter(n => n.step < bars * 16).map(n => ({ ...n, durationSteps: Math.min(n.durationSteps, bars * 16 - n.step) })) })) }))
      }}>{[1, 2, 3, 4, 5, 6, 7, 8].map(n => <option key={n} value={n}>{n} bars</option>)}</select></label>
      <button className={'metro ' + (metronome ? 'active' : '')} aria-pressed={metronome} onClick={() => setMetronome(!metronome)}><Timer size={16}/> Metronome</button>
      <MasterMeter/>
    </div>
    {message && <div className="message" role="status">{message}<button onClick={() => setMessage('')}>Dismiss</button></div>}
    <div className="studio-layout">
      <TrackSidebar tracks={project.tracks} selected={selected} onSelect={setSelected} onUpdate={updateTrack} onDelete={deleteTrack} onBrowse={id => setBrowser({ replace: id })}/>
      <main className="workspace">
        <div className="workspace-heading"><div><div className="kicker"><Waves size={14}/> STUDIO WORKSPACE</div><h1>Production room</h1></div><span className="session-badge"><i/> {playing ? 'Transport running' : 'Session ready'}</span></div>
        <Sequencer track={selectedTrack} bars={project.bars} playing={playing} onUpdate={patch => updateTrack(selected, patch)}/>
        <EffectsRack track={selectedTrack} master={project.masterFx} onTrack={fx => updateTrack(selected, { fx })} onMaster={masterFx => setProject(p => ({ ...p, masterFx }))}/>
        <LiveKeys track={selectedTrack && getInstrumentById(selectedTrack.instrumentId).kind !== 'drum' ? selectedTrack : project.tracks.find(t => getInstrumentById(t.instrumentId).kind !== 'drum')} drumTrack={selectedTrack && getInstrumentById(selectedTrack.instrumentId).kind === 'drum' ? selectedTrack : project.tracks.find(t => getInstrumentById(t.instrumentId).kind === 'drum')}/>
      </main>
    </div>
    {browser && <InstrumentBrowser replacing={!!browser.replace} onClose={() => setBrowser(null)} onPick={pickInstrument}/>}
  </div>
}
