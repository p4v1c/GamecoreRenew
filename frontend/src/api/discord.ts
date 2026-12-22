/** Discord over the game: its switch and its window (backend/services/discord.py). */
import { get, post, postDetailed } from './http'

export interface DiscordState { enabled: boolean; signed_in: boolean; open: boolean }

export const discord = {
  get: () => get<DiscordState>('/discord'),
  setConfig: (enabled: boolean) => post<DiscordState>('/discord/config', { enabled }),
  /** Throws the backend's own sentence: "a game is starting" is worth reading. */
  open: () => postDetailed<DiscordState>('/discord/open'),
}
