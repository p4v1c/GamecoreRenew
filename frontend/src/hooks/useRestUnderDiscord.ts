import { useEffect } from 'react'
import { useStore } from '../store'

/**
 * Discord covers the interface without hiding its window, so whatever a theme
 * animates would go on using the CPU a call needs. CSS animations stop on the
 * class (tokens.css); SVG ones have no CSS switch. A script's own loop, or a
 * sound, has to read `discordOpen` itself.
 */
export function useRestUnderDiscord(): void {
  useEffect(() => useStore.subscribe(({ discordOpen }, before) => {
    if (discordOpen === before.discordOpen) return
    document.documentElement.classList.toggle('under-discord', discordOpen)
    document.querySelectorAll('svg').forEach(svg =>
      discordOpen ? svg.pauseAnimations?.() : svg.unpauseAnimations?.())
  }), [])
}
