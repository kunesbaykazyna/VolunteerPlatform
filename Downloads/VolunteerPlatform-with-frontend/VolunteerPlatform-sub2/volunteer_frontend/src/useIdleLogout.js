import { useEffect } from 'react'

// Auto logout after a period with no activity (session timeout).
// The JWT itself still expires after 30 minutes on the backend; this closes
// the session earlier if the user walks away from the computer.
export const IDLE_LIMIT_MS = 15 * 60 * 1000 // 15 minutes
const CHECK_EVERY_MS = 30 * 1000 // check twice a minute
const ACTIVITY_KEY = 'lastActivity' // shared by all open tabs
const EVENTS = ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart']

export function isIdleTooLong(lastActivity, now = Date.now()) {
  return Boolean(lastActivity) && now - Number(lastActivity) > IDLE_LIMIT_MS
}

export default function useIdleLogout(enabled, onIdle) {
  useEffect(() => {
    if (!enabled) return undefined

    // The browser was closed and opened again much later: log out at once
    if (isIdleTooLong(localStorage.getItem(ACTIVITY_KEY))) {
      onIdle()
      return undefined
    }

    let lastWrite = 0
    const markActive = () => {
      const now = Date.now()
      if (now - lastWrite < 5000) return // write at most once in 5 seconds
      lastWrite = now
      localStorage.setItem(ACTIVITY_KEY, String(now))
    }
    markActive()

    EVENTS.forEach((name) => window.addEventListener(name, markActive, { passive: true }))
    const timer = setInterval(() => {
      if (isIdleTooLong(localStorage.getItem(ACTIVITY_KEY))) onIdle()
    }, CHECK_EVERY_MS)

    return () => {
      EVENTS.forEach((name) => window.removeEventListener(name, markActive))
      clearInterval(timer)
    }
  }, [enabled, onIdle])
}
