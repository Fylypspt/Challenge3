// Live data from /stream. Every page reads from `live`, and it updates by itself.
/** @import { Alert, Machine, MachineStatus } from './types.js' */

import { stateOf } from './machines.js'

const RECONNECT_AFTER_MS = 3000
// Machines send every second. When nothing comes in for this long, the stream is stuck
// (for example the dev proxy keeps it open after FastAPI restarts), so it opens a new one.
const STALE_AFTER_MS = 10000

/**
 * @type {{
 *   statuses: Record<string, MachineStatus>,
 *   alerts: Record<number, Alert>,
 *   stateSince: Record<string, number>,
 *   lastSeenAt: Record<string, number>,
 *   isConnected: boolean,
 *   lastMessageAt: number | null,
 *   disconnectedAt: number | null,
 * }}
 */
export const live = $state({
  statuses: {},
  alerts: {},
  stateSince: {},
  // When each machine last sent real data (an offline message does not count)
  lastSeenAt: {},
  isConnected: false,
  lastMessageAt: null,
  disconnectedAt: null,
})

// A short hiccup is not shown, only a connection that stays away for this long
const LOST_AFTER_MS = 3000

/** True when the stream has been gone for a few seconds. @param {number} now */
export function isConnectionLost(now) {
  return live.disconnectedAt !== null && now - live.disconnectedAt > LOST_AFTER_MS
}

/** @type {EventSource | null} */
let source = null
/** @type {ReturnType<typeof setTimeout> | undefined} */
let reconnectTimer
/** @type {ReturnType<typeof setInterval> | undefined} */
let staleTimer
let lastActivityAt = 0

/** Fills in the last known status of each machine, so the page is not empty while the stream starts. @param {Machine[]} machines */
export function seedStatuses(machines) {
  for (const machine of machines) {
    if (live.statuses[machine.machine_id]) continue
    if (machine.status?.ts) live.lastSeenAt[machine.machine_id] = Date.parse(machine.status.ts)
    live.statuses[machine.machine_id] = machine.is_offline
      ? { ...(machine.status ?? {}), machine_id: machine.machine_id, state: 'offline' }
      : (machine.status ?? { machine_id: machine.machine_id, state: 'offline' })
  }
}

/** @param {MachineStatus} update */
function receiveStatus(update) {
  const previous = live.statuses[update.machine_id]
  const next = { ...previous, ...update }
  if (previous && stateOf(previous) !== stateOf(next)) {
    live.stateSince[update.machine_id] = Date.now()
  }
  live.statuses[update.machine_id] = next
  live.lastMessageAt = Date.now()
  if (update.state !== 'offline') live.lastSeenAt[update.machine_id] = Date.now()
}

/** @param {Alert} alert */
function receiveAlert(alert) {
  if (alert.solved_at) {
    delete live.alerts[alert.id]
  } else {
    live.alerts[alert.id] = alert
  }
}

/**
 * Opens the stream. If it drops, it tries again every few seconds.
 * @param {() => void} onLoggedOut called when the login has expired
 */
export function startLive(onLoggedOut) {
  stopLive()
  source = new EventSource('/stream')
  lastActivityAt = Date.now()
  staleTimer = setInterval(() => {
    if (Date.now() - lastActivityAt > STALE_AFTER_MS) reconnect(onLoggedOut)
  }, STALE_AFTER_MS / 2)

  source.onopen = () => {
    lastActivityAt = Date.now()
    live.isConnected = true
    live.disconnectedAt = null
    // The stream sends every open alert again right after connecting
    live.alerts = {}
  }

  source.onmessage = (event) => {
    lastActivityAt = Date.now()
    try {
      receiveStatus(JSON.parse(event.data))
    } catch {
      // A broken message is skipped, the next one comes within a second
    }
  }

  source.addEventListener('alert', (event) => {
    lastActivityAt = Date.now()
    try {
      receiveAlert(JSON.parse(event.data))
    } catch {
      // Skipped, the stream sends open alerts again after a reconnect
    }
  })

  source.onerror = () => {
    live.isConnected = false
    live.disconnectedAt ??= Date.now()
    // The browser retries by itself, unless the server refused the stream (for example after logging out)
    if (source?.readyState === EventSource.CLOSED) {
      reconnectTimer = setTimeout(() => reconnect(onLoggedOut), RECONNECT_AFTER_MS)
    }
  }
}

/** @param {() => void} onLoggedOut */
async function reconnect(onLoggedOut) {
  try {
    const response = await fetch('/me')
    if (response.status === 401) {
      stopLive()
      onLoggedOut()
      return
    }
  } catch {
    // The backend is still down, try again below
  }
  startLive(onLoggedOut)
}

export function stopLive() {
  clearTimeout(reconnectTimer)
  clearInterval(staleTimer)
  source?.close()
  source = null
  live.isConnected = false
}

/** Forget everything, used when logging out. */
export function clearLive() {
  stopLive()
  live.statuses = {}
  live.alerts = {}
  live.stateSince = {}
  live.lastSeenAt = {}
  live.lastMessageAt = null
  live.disconnectedAt = null
}
