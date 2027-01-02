import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowUpRight,
  AudioLines,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Download,
  FolderOpen,
  GripVertical,
  Headphones,
  LayoutDashboard,
  Music,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  RefreshCw,
  Search,
  Sliders,
  Trash2,
  X,
} from 'lucide-react'
import { StemAudioEngine, type StemControl, type StemName } from './audio/StemAudioEngine'
import {
  API_URL,
  LOCAL_DRAG_MIME,
  UI_THEMES,
  request,
  type Job,
  type LibraryFolder,
  type LibraryResponse,
  type Model,
  type UiPrefs,
} from './api'
import { DropZone } from './components/DropZone'
import { WaveformTimeline } from './components/WaveformTimeline'
import { StemMixer, allNames, type Preset } from './components/StemMixer'
import { TransportBar } from './components/TransportBar'
import { CustomizePanel } from './components/CustomizePanel'
import { ImportModelModal, type PendingImport } from './components/ImportModelModal'
import { GuidedTourOverlay, HelpGuideModal, TOUR_STEPS } from './components/HelpGuideModal'
import { StudioVisualizerModal, type LyricsPayload } from './components/StudioVisualizerModal'
import { analyzeDrums, buildDemoDrumAnalysis, type DrumAnalysis } from './audio/drumAnalyzer'
import {
  analyzeHarmony,
  buildDemoHarmonyAnalysis,
  mergeBackendAnalysis,
  transposeHarmony,
  type BackendAnalysisResponse,
  type HarmonyAnalysis,
} from './audio/harmonyAnalyzer'
import './style.css'

const defaults = (names: StemName[]): StemControl[] => names.map(name => ({ name, muted: false, solo: false, volume: 1 }))

const PREFS_KEY = 'bandlab_local_ui_prefs_v1'
type SectionFilter = { date: 'all' | 'today' | '7d'; sort: 'newest' | 'az' | 'za' }
const DEFAULT_SECTION_FILTER: SectionFilter = { date: 'all', sort: 'newest' }
const SECTION_FILTERS_KEY = 'bandlab_section_filters_v1'

function loadSectionFilters(): Record<string, SectionFilter> {
  try {
    const raw = JSON.parse(localStorage.getItem(SECTION_FILTERS_KEY) || '{}')
    return raw && typeof raw === 'object' ? raw : {}
  } catch { return {} }
}

function loadPrefs(): UiPrefs {
  try {
    const raw = localStorage.getItem(PREFS_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<UiPrefs>
      return {
        theme: parsed.theme && parsed.theme in UI_THEMES ? parsed.theme : 'violet',
        mixerLayout: parsed.mixerLayout === 'right' || parsed.mixerLayout === 'bottom' ? parsed.mixerLayout : 'auto',
        density: parsed.density === 'compact' ? 'compact' : 'comfortable',
      }
    }
  } catch { /* ignore */ }
  return { theme: 'violet', mixerLayout: 'auto', density: 'comfortable' }
}

const MODEL_BADGE: Record<Model, string> = {
  studio_ultra: 'Ultra 14',
  studio_pro: 'Pro 7',
  htdemucs_6s: '6-Stem',
  htdemucs: '4-Stem',
}

function App() {
  const engine = useRef<StemAudioEngine | null>(null)
  const loadAbort = useRef<AbortController | null>(null)
  const [prefs, setPrefs] = useState<UiPrefs>(loadPrefs)
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(() => {
    try { return localStorage.getItem('bandlab_sidebar_open') !== '0' } catch { return true }
  })
  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    try {
      const n = Number(localStorage.getItem('bandlab_sidebar_width'))
      return Number.isFinite(n) && n >= 235 && n <= 540 ? n : 268
    } catch { return 268 }
  })
  const [resizingSidebar, setResizingSidebar] = useState(false)
  const [sectionFilters, setSectionFilters] = useState<Record<string, SectionFilter>>(loadSectionFilters)
  const [customizeOpen, setCustomizeOpen] = useState(false)
  const [drumVizOpen, setDrumVizOpen] = useState(false)
  const [drumAnalysis, setDrumAnalysis] = useState<DrumAnalysis>(() => buildDemoDrumAnalysis())
  const [harmonyAnalysis, setHarmonyAnalysis] = useState<HarmonyAnalysis>(() => buildDemoHarmonyAnalysis())
  const [analyzingBackend, setAnalyzingBackend] = useState(false)
  const [preloadedLyrics, setPreloadedLyrics] = useState<LyricsPayload | null>(null)
  const [lyricsLoadingExternal, setLyricsLoadingExternal] = useState(false)
  const [autoSyncState, setAutoSyncState] = useState<{ active: boolean; attempt: number; maxAttempts: number; detail: string }>({
    active: false,
    attempt: 0,
    maxAttempts: 10,
    detail: '',
  })
  const manualLyricsJobsRef = useRef<Set<string>>(new Set())
  const autoSyncAbortRef = useRef<AbortController | null>(null)
  const [transpose, setTranspose] = useState(0)
  const [pendingImports, setPendingImports] = useState<PendingImport[]>([])
  const [selectedLibraryPaths, setSelectedLibraryPaths] = useState<string[]>([])
  const [submittingImport, setSubmittingImport] = useState(false)
  const [model, setModel] = useState<Model>('studio_pro')
  const [controls, setControls] = useState(() => defaults(allNames))
  const [preset, setPreset] = useState<Preset | null>('Full Mix')
  const [job, setJob] = useState<Job | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [libraryFolders, setLibraryFolders] = useState<LibraryFolder[]>([])
  const [libraryQuery, setLibraryQuery] = useState('')
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({
    recent: true,
    'desktop-music': true,
    downloads: false,
  })
  const [pageDragging, setPageDragging] = useState(false)
  const [ready, setReady] = useState(false)
  const [loading, setLoading] = useState(false)
  const [online, setOnline] = useState<boolean | null>(null)
  const [error, setError] = useState('')
  const [playing, setPlaying] = useState(false)
  const [position, setPosition] = useState(0)
  const [region, setRegion] = useState<[number, number]>([0, 0])
  const [looping, setLooping] = useState(false)
  const [rate, setRate] = useState(1)
  const [exporting, setExporting] = useState(false)
  const [help, setHelp] = useState(false)
  const [tourStep, setTourStep] = useState<number | null>(null)
  const [format, setFormat] = useState<'mp3' | 'wav'>('mp3')
  const [peaks, setPeaks] = useState(new Map<StemName, Float32Array>())
  const [duration, setDuration] = useState(0)

  const names = useMemo(() => controls.map(c => c.name), [controls])
  const activeQueueJobs = useMemo(
    () => jobs.filter(j => !['done', 'error'].includes(j.status)),
    [jobs],
  )
  const busy = (!!job && !['done', 'error'].includes(job.status)) || activeQueueJobs.length > 0
  const mixerOnRight = prefs.mixerLayout === 'right' || (prefs.mixerLayout === 'auto' && !sidebarOpen)
  const activeTheme = UI_THEMES[prefs.theme]

  useEffect(() => {
    try { localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)) } catch { /* ignore */ }
  }, [prefs])

  useEffect(() => {
    try { localStorage.setItem('bandlab_sidebar_open', sidebarOpen ? '1' : '0') } catch { /* ignore */ }
  }, [sidebarOpen])

  useEffect(() => {
    try { localStorage.setItem('bandlab_sidebar_width', String(Math.round(sidebarWidth))) } catch { /* ignore */ }
  }, [sidebarWidth])

  useEffect(() => {
    try { localStorage.setItem(SECTION_FILTERS_KEY, JSON.stringify(sectionFilters)) } catch { /* ignore */ }
  }, [sectionFilters])

  const getSectionFilter = useCallback(
    (key: string): SectionFilter => sectionFilters[key] || DEFAULT_SECTION_FILTER,
    [sectionFilters],
  )

  const updateSectionFilter = useCallback((key: string, patch: Partial<SectionFilter>) => {
    setSectionFilters(prev => ({
      ...prev,
      [key]: { ...(prev[key] || DEFAULT_SECTION_FILTER), ...patch },
    }))
  }, [])

  function startSidebarResize(e: React.MouseEvent) {
    if (!sidebarOpen) return
    e.preventDefault()
    const startX = e.clientX
    const startW = sidebarWidth
    setResizingSidebar(true)
    const onMove = (ev: MouseEvent) => {
      const next = Math.max(235, Math.min(540, startW + (ev.clientX - startX)))
      setSidebarWidth(next)
    }
    const onUp = () => {
      setResizingSidebar(false)
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const refresh = useCallback(async () => {
    try {
      const [, list, lib] = await Promise.all([
        request('/api/health'),
        request<Job[]>('/api/jobs'),
        request<LibraryResponse>('/api/library').catch(() => ({ folders: [] })),
      ])
      setOnline(true)
      setJobs(list)
      setLibraryFolders(lib.folders)
    } catch {
      setOnline(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => void refresh(), 25000)
    return () => clearInterval(timer)
  }, [refresh])

  useEffect(() => () => { loadAbort.current?.abort(); engine.current?.dispose() }, [])

  const loadJob = useCallback(async (j: Job) => {
    loadAbort.current?.abort()
    const abort = new AbortController(); loadAbort.current = abort
    engine.current?.pause(); setPlaying(false); setReady(false); setLoading(true); setError(''); setJob(j)
    try {
      if (!j.stems?.length) throw new Error('This job has no stems.')
      const e = engine.current ?? (engine.current = new StemAudioEngine())
      await e.load(j.stems, API_URL, abort.signal)
      if (abort.signal.aborted) return
      const freshControls = defaults(j.stems.map(s => s.name))
      setControls(freshControls); e.setMix(freshControls)
      setPreset('Full Mix'); setPeaks(new Map(e.peaks)); setDuration(e.duration)
      setRegion([0, e.duration]); setPosition(0); setLooping(false)
      await e.setRate(1); setRate(1); setReady(true)
    } catch (err) { if (!abort.signal.aborted) setError(err instanceof Error ? err.message : 'Could not load stems') }
    finally { if (!abort.signal.aborted) setLoading(false) }
  }, [])

  const confirmPendingImport = useCallback(async () => {
    if (!pendingImports.length || submittingImport) return
    setSubmittingImport(true)
    setError('')
    try {
      const createdJobs: Job[] = []
      for (const item of pendingImports) {
        if (item.kind === 'local') {
          const created = await request<Job>('/api/jobs/from-path', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ file_path: item.path, model }),
          })
          createdJobs.push(created)
        } else {
          const form = new FormData()
          form.append('file', item.file)
          form.append('model', model)
          const created = await request<Job>('/api/jobs', { method: 'POST', body: form })
          createdJobs.push(created)
        }
      }
      setPendingImports([])
      setSelectedLibraryPaths([])
      if (createdJobs.length > 0) {
        if (!job || job.status === 'error') {
          engine.current?.pause(); setPlaying(false); setReady(false)
          setJob(createdJobs[0])
        } else if (createdJobs.length === 1) {
          engine.current?.pause(); setPlaying(false); setReady(false)
          setJob(createdJobs[0])
        }
        void refresh()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import failed')
    } finally {
      setSubmittingImport(false)
    }
  }, [pendingImports, submittingImport, model, job, refresh])

  const cancelActiveJob = useCallback(async (targetId?: string) => {
    const id = targetId || job?.job_id
    if (!id) return
    try {
      await request('/api/jobs/' + encodeURIComponent(id) + '/cancel', { method: 'POST' })
    } catch { /* ignore if already finished */ }
    if (job?.job_id === id) setJob(null)
    void refresh()
  }, [job, refresh])

  useEffect(() => {
    if (!activeQueueJobs.length) return
    const timer = window.setInterval(() => void refresh(), 2200)
    return () => clearInterval(timer)
  }, [activeQueueJobs.length, refresh])

  useEffect(() => {
    if (!job) return
    if (job.status === 'done') return
    if (job.status === 'error') { setError(job.error || 'Separation failed'); return }
    let cancelled = false
    const poll = async () => {
      try {
        const next = await request<Job>('/api/jobs/' + encodeURIComponent(job.job_id))
        if (cancelled) return
        setJob(next)
        if (next.status === 'done') { void loadJob(next); void refresh() }
        else if (next.status === 'error') { setError(next.error || 'Separation failed'); void refresh() }
      } catch (err) { if (!cancelled) setError(err instanceof Error ? err.message : 'Progress unavailable') }
    }
    const timer = window.setTimeout(() => void poll(), 1200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [job, loadJob, refresh])

  useEffect(() => {
    if (!playing) return
    let id = 0
    const tick = () => {
      const e = engine.current
      if (!e) return
      setPosition(e.currentTime)
      if (!e.isPlaying) { setPlaying(false); return }
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(id)
  }, [playing])

  async function togglePlay() {
    const e = engine.current
    if (!ready || !e) return
    try {
      if (e.isPlaying) { e.pause(); setPosition(e.currentTime); setPlaying(false) }
      else { await e.play(); setPlaying(e.isPlaying) }
    } catch { setError('Audio playback could not start.') }
  }
  function seek(n: number) { if (!ready) return; void engine.current?.seek(n); setPosition(n) }
  function changeRegion(a: number, b: number) {
    if (!ready) return
    const start = Math.max(0, a), end = Math.min(duration, b)
    setRegion([start, end]); void engine.current?.setRegion(start, end, looping)
  }
  function toggleLoop() {
    if (!ready) return
    const next = !looping; setLooping(next); void engine.current?.setRegion(region[0], region[1], next)
  }

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input, select, button, textarea, [contenteditable]') || e.repeat) return
      if (e.code === 'Space' && ready) { e.preventDefault(); void togglePlay() }
      if (e.key.toLowerCase() === 'l' && ready) { e.preventDefault(); toggleLoop() }
      if (e.key.toLowerCase() === 'b' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); setSidebarOpen(s => !s) }
    }
    window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key)
  })

  // BandLab Cross-App AI Copilot Bridge (Practice Studio :5173)
  useEffect(() => {
    const matchStems = (requested: string[], name: string) => {
      if (requested.includes('all')) return true
      const n = name.toLowerCase()
      return requested.some(r => {
        if (r === 'vocals') return n === 'vocals' || n === 'backing_vocals' || n === 'vocal_fx'
        if (r === 'lead_vocals') return n === 'vocals'
        if (r === 'drums') return ['drums', 'kick', 'snare', 'hihat', 'toms', 'ride', 'crash'].includes(n)
        if (r === 'wind') return n === 'wind_brass'
        return n === r
      })
    }
    ;(window as unknown as Record<string, unknown>).BANDLAB_APP_BRIDGE = {
      app: 'studio',
      execute(cmd: { action: string; payload?: Record<string, unknown> }) {
        const p = cmd.payload || {}
        const reqStems = Array.isArray(p.stems) ? (p.stems as string[]) : []
        if (cmd.action === 'studio_mute') {
          const next = controls.map(c => (matchStems(reqStems, c.name) ? { ...c, muted: true, solo: false } : c))
          mix(next)
        } else if (cmd.action === 'studio_unmute') {
          const next = controls.map(c => (matchStems(reqStems, c.name) ? { ...c, muted: false } : c))
          mix(next)
        } else if (cmd.action === 'studio_solo') {
          const next = controls.map(c => ({ ...c, solo: matchStems(reqStems, c.name), muted: false }))
          mix(next)
        } else if (cmd.action === 'studio_volume') {
          const next = controls.map(c => {
            if (!matchStems(reqStems, c.name)) return c
            const vol = typeof p.volume === 'number'
              ? p.volume
              : Math.max(0, Math.min(2, c.volume + (typeof p.delta === 'number' ? p.delta : 0)))
            return { ...c, volume: vol, muted: false }
          })
          mix(next)
        } else if (cmd.action === 'studio_preset') {
          const map: Record<string, Preset> = {
            karaoke: 'No Vocals (Instrumental)',
            no_drums: 'No Drums',
            no_guitar: 'No Guitar',
            no_piano: 'No Piano',
            only_lead: 'Lead Only (Dry)',
            only_vocal_fx: 'Vocal FX Only',
            rhythm_section: 'Drums + Bass Only',
            full_mix: 'Full Mix',
          }
          applyPreset(map[String(p.preset || 'full_mix')] || 'Full Mix')
        } else if (cmd.action === 'studio_playback') {
          if (p.cmd === 'pause') { engine.current?.pause(); setPlaying(false) }
          else if (p.cmd === 'loop') { toggleLoop() }
          else if (p.cmd === 'rewind') { void engine.current?.seek(region[0]) }
          else if (ready) { void togglePlay() }
        }
      },
    }
  })

  const deleteSession = useCallback(async (e: React.MouseEvent, jobId: string) => {
    e.stopPropagation()
    try {
      await request('/api/jobs/' + encodeURIComponent(jobId), { method: 'DELETE' })
      if (job?.job_id === jobId) {
        engine.current?.pause()
        setPlaying(false)
        setReady(false)
        setJob(null)
      }
      void refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete session')
    }
  }, [job, refresh])

  function mix(c: StemControl[]) { setControls(c); setPreset(null); engine.current?.setMix(c) }
  function applyPreset(p: Preset) {
    const vocalSet = new Set<StemName>(['vocals', 'backing_vocals', 'vocal_fx'])
    const drumSet = new Set<StemName>(['drums', 'kick', 'snare', 'hihat', 'toms', 'ride', 'crash'])
    const pick = (fn: (n: StemName) => boolean) => names.filter(fn)

    let allowed: StemName[] = names
    switch (p) {
      case 'Full Mix': allowed = names; break
      case 'No Vocals (Instrumental)': allowed = pick(n => !vocalSet.has(n)); break
      case 'All Vocals (Acapella)': allowed = pick(n => vocalSet.has(n)); break
      case 'Lead Only (Dry)': allowed = pick(n => n === 'vocals'); break
      case 'Backing Only': allowed = pick(n => n === 'backing_vocals'); break
      case 'Vocal FX Only': allowed = pick(n => n === 'vocal_fx'); break
      case 'Lead + Backing (No FX)': allowed = pick(n => n === 'vocals' || n === 'backing_vocals'); break
      case 'No Lead (Karaoke)': allowed = pick(n => n !== 'vocals'); break
      case 'Drums + Bass Only': allowed = pick(n => drumSet.has(n) || n === 'bass'); break
      case 'Drums Only': allowed = pick(n => drumSet.has(n)); break
      case 'No Drums': allowed = pick(n => !drumSet.has(n)); break
      case 'Kick + Snare Only': allowed = pick(n => n === 'kick' || n === 'snare' || n === 'drums'); break
      case 'Kick + Bass Groove': allowed = pick(n => n === 'kick' || n === 'bass'); break
      case 'No Kick': allowed = pick(n => n !== 'kick'); break
      case 'No Snare': allowed = pick(n => n !== 'snare'); break
      case 'Guitar Only': allowed = pick(n => n === 'guitar'); break
      case 'No Guitar': allowed = pick(n => n !== 'guitar'); break
      case 'Piano Only': allowed = pick(n => n === 'piano'); break
      case 'No Piano': allowed = pick(n => n !== 'piano'); break
      case 'Bass Only': allowed = pick(n => n === 'bass'); break
      case 'No Bass': allowed = pick(n => n !== 'bass'); break
      case 'Wind / Brass Only': allowed = pick(n => n === 'wind_brass'); break
      case 'Synth / Other Only': allowed = pick(n => n === 'other'); break
      case 'No Synth / Other': allowed = pick(n => n !== 'other'); break
    }
    const next = controls.map(c => ({ ...c, solo: false, muted: !allowed.includes(c.name), volume: 1 }))
    setControls(next); setPreset(p); engine.current?.setMix(next)
  }

  async function exportMix() {
    if (!job || !ready) return
    const stems = controls.filter(c => (controls.some(x => x.solo) ? c.solo : !c.muted) && c.volume > 0)
      .map(c => ({ name: c.name, volume: c.volume }))
    if (!stems.length || region[1] <= region[0]) { setError('Select at least one audible stem and a valid trim region.'); return }
    setExporting(true); setError('')
    try {
      const res = await fetch(API_URL + '/api/jobs/' + encodeURIComponent(job.job_id) + '/export', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ start_sec: region[0], end_sec: region[1], format, stems, transpose_semitones: transpose })
      })
      if (!res.ok) throw new Error('Export failed (' + res.status + ')')
      const url = URL.createObjectURL(await res.blob())
      const a = document.createElement('a'); a.href = url
      a.download = job.filename.replace(/\.[^.]+$/, '') + '_trim.' + format
      a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) { setError(err instanceof Error ? err.message : 'Export failed') }
    finally { setExporting(false) }
  }

  async function handleAddFolder(path: string, name?: string) {
    const res = await request<LibraryResponse>('/api/library/folders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, name }),
    })
    setLibraryFolders(res.folders)
  }

  async function handleRemoveFolder(id: string) {
    const res = await request<LibraryResponse>('/api/library/folders/' + encodeURIComponent(id), {
      method: 'DELETE',
    })
    setLibraryFolders(res.folders)
  }

  function toggleSection(key: string) {
    setOpenSections(prev => ({ ...prev, [key]: !prev[key] }))
  }

  function handleWorkspaceDrop(e: React.DragEvent<HTMLElement>) {
    e.preventDefault()
    setPageDragging(false)
    const localPath = e.dataTransfer.getData(LOCAL_DRAG_MIME)
    if (localPath) {
      const name = localPath.split(/[\\/]/).pop() || localPath
      setPendingImports([{ kind: 'local', path: localPath, name }])
      return
    }
    const files = Array.from(e.dataTransfer.files || []).filter(f =>
      /\.(mp4|mp3|wav|m4a|mov|mkv|flac|ogg|webm)$/i.test(f.name)
    )
    if (files.length) {
      setPendingImports(files.map(file => ({ kind: 'file', file, name: file.name })))
    }
  }

  function toggleLibrarySelect(path: string) {
    setSelectedLibraryPaths(prev =>
      prev.includes(path) ? prev.filter(p => p !== path) : [...prev, path]
    )
  }

  function toggleFolderSelectAll(paths: string[]) {
    if (!paths.length) return
    setSelectedLibraryPaths(prev => {
      const allChecked = paths.every(p => prev.includes(p))
      if (allChecked) {
        const drop = new Set(paths)
        return prev.filter(p => !drop.has(p))
      }
      const merged = new Set(prev)
      for (const p of paths) merged.add(p)
      return Array.from(merged)
    })
  }

  function startBulkFromSelected() {
    if (!selectedLibraryPaths.length) return
    const items: PendingImport[] = selectedLibraryPaths.map(path => ({
      kind: 'local',
      path,
      name: path.split(/[\\/]/).pop() || path,
    }))
    setPendingImports(items)
  }

  const completedJobs = useMemo(() => jobs.filter(j => j.status === 'done'), [jobs])
  const q = libraryQuery.trim().toLowerCase()

  const matchesDateFilter = useCallback((dateMode: SectionFilter['date'], epochSec?: number) => {
    if (dateMode === 'all') return true
    if (!epochSec) return false
    const now = new Date()
    if (dateMode === 'today') {
      const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000
      return epochSec >= startOfToday
    }
    return epochSec >= (now.getTime() / 1000) - 7 * 86400
  }, [])

  const recentFilter = getSectionFilter('recent')
  const filteredCompletedJobs = useMemo(() => {
    const list = completedJobs.filter(j =>
      (!q || j.filename.toLowerCase().includes(q)) && matchesDateFilter(recentFilter.date, j.created_at)
    )
    return [...list].sort((a, b) => {
      if (recentFilter.sort === 'az') return a.filename.localeCompare(b.filename, undefined, { sensitivity: 'base' })
      if (recentFilter.sort === 'za') return b.filename.localeCompare(a.filename, undefined, { sensitivity: 'base' })
      return (b.created_at || 0) - (a.created_at || 0)
    })
  }, [completedJobs, q, matchesDateFilter, recentFilter])

  function renderSectionFilterBar(sectionKey: string, label: string, visiblePaths?: string[]) {
    const f = getSectionFilter(sectionKey)
    const hasSelectAll = Array.isArray(visiblePaths)
    const checkedCount = hasSelectAll ? visiblePaths.filter(p => selectedLibraryPaths.includes(p)).length : 0
    const allChecked = hasSelectAll && visiblePaths.length > 0 && checkedCount === visiblePaths.length
    const someChecked = hasSelectAll && checkedCount > 0 && checkedCount < visiblePaths.length
    return (
      <div className="section-filter-bar" role="group" aria-label={`Filter and sort ${label}`}>
        {hasSelectAll && (
          <label
            className={'select-all-chip ' + (allChecked ? 'active' : '')}
            title={
              visiblePaths.length === 0
                ? `No songs to select in ${label}`
                : allChecked
                  ? `Uncheck all ${visiblePaths.length} visible song(s) in ${label}`
                  : `Check all ${visiblePaths.length} visible song(s) in ${label}`
            }
          >
            <input
              type="checkbox"
              className="library-check"
              disabled={visiblePaths.length === 0}
              checked={allChecked}
              ref={el => { if (el) el.indeterminate = someChecked }}
              onChange={() => toggleFolderSelectAll(visiblePaths)}
              aria-label={`Select all visible songs in ${label}`}
            />
            <span>All</span>
          </label>
        )}
        <div className="filter-pills">
          {([
            ['all', 'All'],
            ['today', 'Today'],
            ['7d', '7D'],
          ] as const).map(([val, text]) => (
            <button
              key={val}
              className={'filter-pill ' + (f.date === val ? 'active' : '')}
              onClick={() => updateSectionFilter(sectionKey, { date: val })}
              title={val === 'today' ? `Only ${label} added today` : val === '7d' ? `${label} added in the last 7 days` : `All ${label}`}
            >
              {text}
            </button>
          ))}
        </div>
        <select
          className="filter-sort-select"
          aria-label={`Sort ${label}`}
          value={f.sort}
          onChange={e => updateSectionFilter(sectionKey, { sort: e.target.value as SectionFilter['sort'] })}
          title={`Sort ${label} by Recent Add or Name`}
        >
          <option value="newest">Recent</option>
          <option value="az">A–Z</option>
          <option value="za">Z–A</option>
        </select>
      </div>
    )
  }

  const themeStyle = {
    '--accent': activeTheme.accent,
    '--accent-soft': activeTheme.soft,
    '--accent-border': activeTheme.border,
    '--accent-text': activeTheme.text,
    '--accent-ink': activeTheme.ink,
  } as React.CSSProperties

  // Reset transpose when switching songs
  useEffect(() => {
    setTranspose(0)
    void engine.current?.setTranspose(0)
    setPreloadedLyrics(null)
  }, [job?.job_id])

  const takeManualLyricsControl = useCallback((targetJobId?: string | null) => {
    const id = targetJobId || job?.job_id
    if (id) manualLyricsJobsRef.current.add(id)
    autoSyncAbortRef.current?.abort()
    autoSyncAbortRef.current = null
    setLyricsLoadingExternal(false)
    setAutoSyncState({ active: false, attempt: 0, maxAttempts: 10, detail: '' })
  }, [job?.job_id])

  // Auto-analyze Drums + Studio NNLS+Bass Chords/Key + Smart 1-10 Attempt Auto-Vocal-Sync on first song select!
  useEffect(() => {
    if (!ready || !engine.current || !duration || !job?.job_id) {
      setDrumAnalysis(buildDemoDrumAnalysis())
      setHarmonyAnalysis(buildDemoHarmonyAnalysis())
      setPreloadedLyrics(null)
      setAutoSyncState({ active: false, attempt: 0, maxAttempts: 10, detail: '' })
      return
    }
    const currentJobId = job.job_id
    const getter = (name: StemName) => engine.current?.getBuffer(name)
    const localDrums = analyzeDrums(getter, duration)
    const localHarmony = analyzeHarmony(getter, duration)
    setDrumAnalysis(localDrums)
    setHarmonyAnalysis(localHarmony)

    const ctrl = new AbortController()
    setAnalyzingBackend(true)
    fetch(`${API_URL}/api/jobs/${encodeURIComponent(currentJobId)}/analysis`, { signal: ctrl.signal })
      .then(r => (r.ok ? r.json() : null))
      .then((backendData: BackendAnalysisResponse | null) => {
        if (backendData && backendData.segments?.length) {
          setHarmonyAnalysis(prev => mergeBackendAnalysis(prev, backendData))
        }
      })
      .catch(() => { /* fallback to local harmony */ })
      .finally(() => setAnalyzingBackend(false))

    // Smart 1-10 Attempt Auto-Vocal-Sync Loop (stops immediately when high-accuracy locked OR user takes manual control)
    autoSyncAbortRef.current?.abort()
    const syncCtrl = new AbortController()
    autoSyncAbortRef.current = syncCtrl

    const scoreLyrics = (d: LyricsPayload | null): number => {
      if (!d || !d.lines?.length) return 0
      const conf = typeof d.sync_confidence === 'number' ? d.sync_confidence : (d.vocal_synced ? 0.65 : 0.2)
      return conf + (d.mms_refined ? 0.35 : 0) + (d.vocal_synced ? 0.25 : 0)
    }
    const isLockedAccurate = (d: LyricsPayload | null): boolean =>
      Boolean(d && d.lines?.length >= 3 && d.vocal_synced && d.mms_refined && (d.sync_confidence ?? 0) >= 0.75)

    const runAutoVocalSync = async () => {
      const MAX_ATTEMPTS = 10
      let bestData: LyricsPayload | null = null
      let bestScore = -1

      setLyricsLoadingExternal(true)
      try {
        for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
          if (syncCtrl.signal.aborted || manualLyricsJobsRef.current.has(currentJobId)) break

          setAutoSyncState({
            active: true,
            attempt,
            maxAttempts: MAX_ATTEMPTS,
            detail:
              attempt === 1
                ? 'Checking cached RTX neural sync…'
                : attempt === 2
                  ? 'Forced-aligning lyrics to vocal stem…'
                  : attempt === 3
                    ? 'Re-transcribing isolated vocal chunks…'
                    : attempt === 4
                      ? 'Switching to direct voice-only neural sync…'
                      : `Refining vocal sync accuracy (attempt ${attempt}/${MAX_ATTEMPTS})…`,
          })

          let data: LyricsPayload | null = null
          try {
            if (attempt === 1) {
              const r = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(currentJobId)}/lyrics`, {
                signal: syncCtrl.signal,
              })
              if (r.ok) data = await r.json()
            } else {
              const mode = attempt === 4 || (attempt >= 6 && attempt % 2 === 0) ? 'whisper_only' : 'align'
              const forceTranscribe = attempt === 3 || attempt === 5 || attempt === 8
              const r = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(currentJobId)}/lyrics/sync`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mode, force_transcribe: forceTranscribe }),
                signal: syncCtrl.signal,
              })
              if (r.ok) data = await r.json()
            }
          } catch {
            if (syncCtrl.signal.aborted) break
          }

          if (syncCtrl.signal.aborted || manualLyricsJobsRef.current.has(currentJobId)) break

          const sc = scoreLyrics(data)
          if (data && sc > bestScore) {
            bestData = data
            bestScore = sc
            setPreloadedLyrics(data)
          }

          // Stop immediately once high-accuracy vocal lock is achieved (or user has custom lyrics)
          if (isLockedAccurate(bestData) || data?.source === 'custom') {
            break
          }

          // Brief pause before next retry attempt
          await new Promise<void>(resolve => {
            const t = window.setTimeout(resolve, attempt < 4 ? 700 : 1800)
            syncCtrl.signal.addEventListener('abort', () => { clearTimeout(t); resolve() }, { once: true })
          })
        }
      } finally {
        if (!syncCtrl.signal.aborted) {
          setLyricsLoadingExternal(false)
          setAutoSyncState({ active: false, attempt: 0, maxAttempts: 10, detail: '' })
        }
      }
    }

    if (!manualLyricsJobsRef.current.has(currentJobId)) {
      void runAutoVocalSync()
    } else {
      // User already switched to manual mode for this song — just fetch cached lyrics once
      fetch(`${API_URL}/api/jobs/${encodeURIComponent(currentJobId)}/lyrics`, { signal: ctrl.signal })
        .then(r => (r.ok ? r.json() : null))
        .then((data: LyricsPayload | null) => { if (data) setPreloadedLyrics(data) })
        .catch(() => {})
    }

    return () => {
      ctrl.abort()
      syncCtrl.abort()
    }
  }, [ready, duration, job?.job_id])

  const transposedHarmony = useMemo(
    () => transposeHarmony(harmonyAnalysis, transpose),
    [harmonyAnalysis, transpose]
  )

  function handleTranspose(nextSt: number) {
    const clamped = Math.max(-6, Math.min(6, Math.round(nextSt)))
    setTranspose(clamped)
    void engine.current?.setTranspose(clamped)
  }

  return (
    <div
      className={'app-shell ' + (sidebarOpen ? 'sidebar-open ' : 'sidebar-collapsed ') + (prefs.density === 'compact' ? 'density-compact' : '')}
      style={themeStyle}
    >
      <aside
        className={'sidebar ' + (sidebarOpen ? '' : 'hidden-bar ') + (resizingSidebar ? 'resizing' : '')}
        style={sidebarOpen ? { width: `${sidebarWidth}px` } : undefined}
        data-tour="sidebar"
      >
        <div className="brand">
          <div className="brand-mark"><AudioLines size={22} /></div>
          <div className="brand-copy">
            <strong>BandLab <em>Local</em></strong>
            <small>STUDIO WORKSPACE</small>
          </div>
          <button
            className="sidebar-toggle-btn"
            title="Hide sidebar (Ctrl+B)"
            aria-label="Hide sidebar"
            onClick={() => setSidebarOpen(false)}
          >
            <PanelLeftClose size={16} />
          </button>
        </div>

        <div className="side-label">WORKSPACE</div>
        <div className="nav-active"><LayoutDashboard size={17} /> Practice studio</div>
        <a className="nav-link" href="http://localhost:5174">
          <Sliders size={16} /> Production workshop <ArrowUpRight size={14} className="nav-arrow" />
        </a>
        <a className="nav-link" href="http://localhost:5175">
          <Download size={16} /> Media downloader <ArrowUpRight size={14} className="nav-arrow" />
        </a>
        <a className="nav-link" href="http://localhost:5176">
          <Music size={16} /> Auto-player <ArrowUpRight size={14} className="nav-arrow" />
        </a>

        <div className="library-search">
          <Search size={13} />
          <input
            type="text"
            placeholder="Filter songs…"
            value={libraryQuery}
            onChange={e => setLibraryQuery(e.target.value)}
          />
          {libraryQuery && (
            <button aria-label="Clear filter" title="Clear search" onClick={() => setLibraryQuery('')}>
              <X size={12} />
            </button>
          )}
          <button aria-label="Refresh library" title="Rescan folders & sessions" onClick={() => void refresh()}>
            <RefreshCw size={13} />
          </button>
        </div>

        {selectedLibraryPaths.length > 0 && (
          <div className="bulk-bar">
            <button className="bulk-start-btn" onClick={startBulkFromSelected}>
              Separate Selected ({selectedLibraryPaths.length})
            </button>
            <button className="bulk-clear-btn" onClick={() => setSelectedLibraryPaths([])} title="Clear selection">
              <X size={13} />
            </button>
          </div>
        )}

        <div className="sidebar-accordions">
          {/* Recent Sessions Accordion */}
          <div className="acc-section">
            <button className="acc-header" onClick={() => toggleSection('recent')}>
              {openSections.recent ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              <span>RECENT SESSIONS</span>
              {recentFilter.date !== 'all' && <em className="acc-filter-tag">{recentFilter.date.toUpperCase()}</em>}
              <em className="acc-badge">{filteredCompletedJobs.length}</em>
            </button>
            {openSections.recent && (
              <>
                {renderSectionFilterBar('recent', 'Recent Sessions')}
                <div className="acc-body">
                  {filteredCompletedJobs
                    .slice(0, 30)
                    .map(j => (
                      <div
                        className={'recent-row ' + (job?.job_id === j.job_id ? 'current' : '')}
                        key={j.job_id}
                      >
                        <button
                          className="recent-item"
                          onClick={() => void loadJob(j)}
                          title={`${j.filename} (${MODEL_BADGE[j.model] || j.model})`}
                        >
                          <FolderOpen size={13} className="recent-icon" />
                          <span>{j.filename}</span>
                          <em className={'model-badge model-' + j.model}>{MODEL_BADGE[j.model] || j.model}</em>
                        </button>
                        <button
                          className="recent-del"
                          title="Delete session"
                          aria-label={'Delete ' + j.filename}
                          onClick={e => void deleteSession(e, j.job_id)}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    ))}
                  {filteredCompletedJobs.length === 0 && (
                    <div className="empty-recent">
                      <FolderOpen size={14} />
                      <span>{completedJobs.length === 0 ? 'No sessions yet' : 'No matching sessions'}</span>
                    </div>
                  )}
                </div>
              </>
            )}
          </div>

          {/* Auto-Scanned Local Folders Accordions */}
          {libraryFolders.map(folder => {
            const isOpen = !!openSections[folder.id]
            const fState = getSectionFilter(folder.id)
            const filtered = folder.files
              .filter(f => (!q || f.name.toLowerCase().includes(q)) && matchesDateFilter(fState.date, f.modified))
              .sort((a, b) => {
                if (fState.sort === 'az') return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
                if (fState.sort === 'za') return b.name.localeCompare(a.name, undefined, { sensitivity: 'base' })
                return (b.modified || 0) - (a.modified || 0)
              })
            return (
              <div className="acc-section" key={folder.id}>
                <button className="acc-header" onClick={() => toggleSection(folder.id)} title={folder.path}>
                  {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  {folder.id === 'downloads' ? <Download size={13} /> : <Music size={13} />}
                  <span className="acc-title">{folder.name}</span>
                  {fState.date !== 'all' && <em className="acc-filter-tag">{fState.date.toUpperCase()}</em>}
                  <em className="acc-badge">{filtered.length}</em>
                </button>
                {isOpen && (
                  <>
                    {renderSectionFilterBar(folder.id, folder.name, filtered.map(item => item.path))}
                    <div className="acc-body">
                      {!folder.exists && (
                        <div className="empty-recent"><span>Folder not found</span></div>
                      )}
                      {folder.exists && filtered.length === 0 && (
                        <div className="empty-recent"><span>{folder.files.length === 0 ? 'No music files' : 'No matching files'}</span></div>
                      )}
                      {filtered.map(item => {
                        const checked = selectedLibraryPaths.includes(item.path)
                        return (
                          <div className={'library-row ' + (checked ? 'selected' : '')} key={item.path}>
                            <input
                              type="checkbox"
                              className="library-check"
                              checked={checked}
                              onChange={() => toggleLibrarySelect(item.path)}
                              aria-label={'Select ' + item.name + ' for bulk separation'}
                              title="Check to include in Bulk Separation"
                            />
                            <button
                              className="recent-item library-track"
                              draggable
                              onDragStart={e => {
                                e.dataTransfer.setData(LOCAL_DRAG_MIME, item.path)
                                e.dataTransfer.effectAllowed = 'copy'
                              }}
                              onClick={() => {
                                setPendingImports([{ kind: 'local', path: item.path, name: item.name }])
                              }}
                              title={`Click or drag to choose model: ${item.name}`}
                            >
                              <GripVertical size={12} className="drag-grip" />
                              <span>{item.name}</span>
                              <b className="ext-pill">{item.ext}</b>
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  </>
                )}
              </div>
            )
          })}
        </div>

        <div className="side-bottom">
          <div className="connection">
            <span className={'status-dot ' + (online ? 'online' : '')} />
            <div>
              <strong>Local backend</strong>
              <small>{online === null ? 'Checking…' : online ? 'Connected' : 'Offline'}</small>
            </div>
            <Radio size={15} />
          </div>
        </div>
      </aside>
      {sidebarOpen && (
        <div
          className={'sidebar-resizer ' + (resizingSidebar ? 'dragging' : '')}
          onMouseDown={startSidebarResize}
          onDoubleClick={() => setSidebarWidth(268)}
          title="Drag left/right to resize sidebar (double-click to reset)"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
        />
      )}

      <main
        className={'main ' + (pageDragging ? 'page-dragging' : '')}
        onDragOver={e => { e.preventDefault(); setPageDragging(true) }}
        onDragLeave={e => { if (e.currentTarget === e.target) setPageDragging(false) }}
        onDrop={e => void handleWorkspaceDrop(e)}
      >
        <header className="page-header">
          <div className="header-left">
            {!sidebarOpen && (
              <button
                className="help-button show-sidebar-btn"
                title="Show sidebar (Ctrl+B)"
                onClick={() => setSidebarOpen(true)}
              >
                <PanelLeftOpen size={16} /> Library
              </button>
            )}
            <div>
              <div className="eyebrow header-kicker"><span /> AUDIO WORKSPACE</div>
              <h1>Practice studio</h1>
            </div>
          </div>
          <div className="header-actions" data-tour="header-actions">
            {!sidebarOpen && (
              <a className="help-button" href="http://localhost:5174">
                <Sliders size={15} /> Workshop <ArrowUpRight size={13} />
              </a>
            )}
            <button className="help-button" onClick={() => setCustomizeOpen(true)}>
              <Palette size={15} /> Customize UI
            </button>
            <button className="help-button" onClick={() => setHelp(true)} aria-expanded={help}>
              <CircleHelp size={15} /> Help
            </button>
          </div>
        </header>

        {error && (
          <div role="alert" className="notice error">
            {error}
            <button aria-label="Dismiss error" onClick={() => setError('')}><X size={15} /></button>
          </div>
        )}

        <div data-tour="import">
          <DropZone
            busy={submittingImport}
            onSelectPending={setPendingImports}
          />
        </div>

        {(() => {
          const allActive: Job[] = []
          if (job && !['done', 'error'].includes(job.status)) allActive.push(job)
          for (const qj of activeQueueJobs) {
            if (!allActive.some(a => a.job_id === qj.job_id)) allActive.push(qj)
          }
          if (!allActive.length) return null
          if (allActive.length === 1) {
            const activeBannerJob = allActive[0]
            return (
              <div className="progress-panel">
                <div>
                  <strong>
                    {activeBannerJob.filename} — {activeBannerJob.stage || activeBannerJob.status}
                  </strong>
                  <span className="progress-right">
                    <span>{Math.round(activeBannerJob.progress || 0)}%</span>
                    <button className="cancel-job-btn" onClick={() => void cancelActiveJob(activeBannerJob.job_id)}>Cancel</button>
                  </span>
                </div>
                <progress max="100" value={activeBannerJob.progress || 0} />
              </div>
            )
          }
          const avgPct = Math.round(allActive.reduce((s, j) => s + (j.progress || 0), 0) / allActive.length)
          return (
            <div className="progress-panel multi-wave-panel">
              <div className="wave-head">
                <strong>⚡ RTX GPU Wave · {allActive.length} tracks processing together</strong>
                <span className="progress-right">
                  <span className="queue-pill">Avg {avgPct}%</span>
                </span>
              </div>
              <div className="wave-jobs-grid">
                {allActive.map(aj => (
                  <div className="wave-job-row" key={aj.job_id}>
                    <div className="wave-job-top">
                      <span className="wave-job-name" title={aj.filename}>{aj.filename}</span>
                      <span className="wave-job-stage">{aj.stage || aj.status}</span>
                      <span className="wave-job-pct">{Math.round(aj.progress || 0)}%</span>
                      <button className="cancel-job-btn sm" onClick={() => void cancelActiveJob(aj.job_id)}>×</button>
                    </div>
                    <progress max="100" value={aj.progress || 0} />
                  </div>
                ))}
              </div>
            </div>
          )
        })()}
        {loading && <div className="notice">Loading stem audio…</div>}

        <div className={'studio-body ' + (mixerOnRight ? 'mixer-right' : 'mixer-bottom')}>
          <div className="studio-primary">
            <div className="tour-wrap-flex" data-tour="waveform">
              <WaveformTimeline
                names={names}
                peaks={peaks}
                duration={duration}
                position={position}
                start={region[0]}
                end={region[1]}
                looping={looping}
                preview={!ready}
                onSeek={seek}
                onRegion={changeRegion}
                onOpenDrumViz={() => setDrumVizOpen(true)}
              />
            </div>
            <div data-tour="transport">
              <TransportBar
                ready={ready}
                playing={playing}
                looping={looping}
                rate={rate}
                transpose={transpose}
                detectedKey={transposedHarmony.key}
                position={position}
                duration={duration}
                exporting={exporting}
                onPlay={() => void togglePlay()}
                onLoop={toggleLoop}
                onSeek={seek}
                onRate={n => { setRate(n); void engine.current?.setRate(n) }}
                onTranspose={handleTranspose}
                onExport={() => void exportMix()}
              />
            </div>
          </div>

          <div className="studio-mixer-dock" data-tour="mixer">
            <StemMixer controls={controls} onChange={mix} preset={preset} onPreset={applyPreset} />
          </div>
        </div>

        <footer>
          <span><AudioLines size={14} /> BandLab Local {job?.filename ? `· ${job.filename}` : ''}</span>
          <label>
            Export format
            <select value={format} onChange={e => setFormat(e.target.value as 'mp3' | 'wav')}>
              <option value="mp3">MP3</option>
              <option value="wav">WAV</option>
            </select>
          </label>
        </footer>
      </main>

      {help && (
        <HelpGuideModal
          onClose={() => setHelp(false)}
          onExplore={() => {
            setHelp(false)
            if (TOUR_STEPS[0]?.ensureSidebar) setSidebarOpen(true)
            setTourStep(0)
          }}
        />
      )}

      {tourStep !== null && (
        <GuidedTourOverlay
          stepIndex={tourStep}
          onStepChange={next => {
            if (TOUR_STEPS[next]?.ensureSidebar) setSidebarOpen(true)
            setTourStep(next)
          }}
          onFinish={() => setTourStep(null)}
        />
      )}

      {pendingImports.length > 0 && (
        <ImportModelModal
          pending={pendingImports}
          model={model}
          onSelectModel={setModel}
          onRemoveItem={idx => setPendingImports(prev => prev.filter((_, i) => i !== idx))}
          onConfirm={() => void confirmPendingImport()}
          onCancel={() => setPendingImports([])}
          submitting={submittingImport}
        />
      )}

      {customizeOpen && (
        <CustomizePanel
          prefs={prefs}
          onChangePrefs={setPrefs}
          folders={libraryFolders}
          onAddFolder={handleAddFolder}
          onRemoveFolder={handleRemoveFolder}
          onClose={() => setCustomizeOpen(false)}
        />
      )}

      <StudioVisualizerModal
        open={drumVizOpen}
        initialTab="drums"
        onClose={() => setDrumVizOpen(false)}
        jobId={job?.job_id || null}
        trackName={job?.filename || ''}
        drumAnalysis={drumAnalysis}
        harmonyAnalysis={transposedHarmony}
        originalKeyRoot={harmonyAnalysis.keyRoot}
        analyzingBackend={analyzingBackend}
        preloadedLyrics={preloadedLyrics}
        lyricsLoadingExternal={lyricsLoadingExternal}
        autoSyncState={autoSyncState}
        onTakeManualLyricsControl={() => takeManualLyricsControl(job?.job_id)}
        onLyricsUpdated={setPreloadedLyrics}
        ready={ready}
        playing={playing}
        playbackRate={rate}
        transpose={transpose}
        activePreset={preset}
        getTime={() => engine.current?.currentTime ?? position}
        onSeek={seek}
        onTogglePlay={() => void togglePlay()}
        onRateChange={r => { setRate(r); void engine.current?.setRate(r) }}
        onTransposeChange={handleTranspose}
        onApplyPreset={applyPreset}
      />
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
