/** The sound: output, volume, and the applications that play (backend/routers/settings/audio.py). */
import { get, post } from './http'

/** A program that plays sound. A `game`'s name is still to go through `formatGameName`. */
export interface AppVolume {
  id: string
  name: string
  kind: 'game' | 'app' | 'other'
  volume: number
  muted: boolean
  /** Suspended behind the interface or Discord. */
  paused: boolean
}

export const audio = {
  get: () => get<{ volume: number; muted: boolean }>('/settings/audio'),
  sinks: () => get<{ id: string; name: string; default: boolean }[]>('/settings/audio/sinks'),
  setVolume: (volume: number) => post('/settings/audio/volume', { volume }),
  setSink: (sink: string) => post('/settings/audio/sink', { sink }),
  /** The applications that are playing. Rejects when PipeWire does not answer. */
  apps: () => get<AppVolume[]>('/settings/audio/apps'),
  /** One application's volume (0–100, above 0 ends a mute) or mute. */
  setApp: (app: string, change: { volume?: number; muted?: boolean }) =>
    post('/settings/audio/app', { app, ...change }),
}
