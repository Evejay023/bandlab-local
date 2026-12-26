import { workshopEngine } from '../audio/WorkshopAudioEngine'
import type { WorkshopProject } from '../audio/types'

let session: { project: WorkshopProject; metronome: boolean } | null = null
export function syncSession(project: WorkshopProject, metronome: boolean) {
  session = { project, metronome }
  workshopEngine.syncTracks(project.tracks, project.masterFx)
  workshopEngine.setBpm(project.bpm)
  workshopEngine.setBars(project.bars)
  workshopEngine.setMetronome(metronome)
}
export async function prepareAudio() {
  await workshopEngine.init()
  if (session) syncSession(session.project, session.metronome)
}
