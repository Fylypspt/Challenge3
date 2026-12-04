// Names, states and short messages for the machines.
/** @import { MachineStatus } from './types.js' */

import { formatDuration } from './format.js'

/** "conveyor_1" becomes "Conveyor 1" @param {string} machineId */
export function machineName(machineId) {
  const words = machineId.replaceAll('_', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/**
 * kind decides the color: running (grey), idle (orange, wastes energy),
 * sleep (blue, saves energy), offline and estop.
 * @type {Record<string, { label: string, kind: string }>}
 */
export const STATES = {
  active: { label: 'Running', kind: 'running' },
  baking: { label: 'Baking', kind: 'running' },
  idle: { label: 'Idle', kind: 'idle' },
  hot_idle: { label: 'Hot idle', kind: 'idle' },
  eco_sleep: { label: 'Eco sleep', kind: 'sleep' },
  standby: { label: 'Standby', kind: 'sleep' },
  pressing: { label: 'Pressing', kind: 'running' },
  running: { label: 'Running', kind: 'running' },
  offline: { label: 'Offline', kind: 'offline' },
  estop: { label: 'Emergency stop', kind: 'estop' },
}

/** @param {string} state */
export function stateInfo(state) {
  return STATES[state] ?? { label: state, kind: 'running' }
}

/** The state to show. The emergency stop wins over everything else. @param {MachineStatus | undefined} status */
export function stateOf(status) {
  if (!status) return 'offline'
  if (status.state === 'offline') return 'offline'
  if (status.is_estop_pressed) return 'estop'
  return status.state
}

/**
 * The AI sleep advice, only while the belt is on. The backend sends null when the advice is off.
 * @param {import('./types.js').MachineStatus | undefined} status
 */
export function aiAdviceOf(status) {
  const state = stateOf(status)
  if (state !== 'active' && state !== 'idle') return null
  return status?.ai ?? null
}

/**
 * The line under the power number, like "Idle for 2 min, no products on the belt".
 * @param {string} state
 * @param {number | null} seconds how long the machine is in this state, null when unknown
 * @param {boolean} isAtLeast true when it is in this state for longer than we can see
 */
export function stateMessage(state, seconds, isAtLeast) {
  const forHowLong = seconds === null ? '' : ` for ${isAtLeast ? 'more than ' : ''}${formatDuration(seconds)}`
  switch (state) {
    case 'active':
      return 'Running, products on the belt'
    case 'baking':
      return 'Baking products'
    case 'idle':
      return `Idle${forHowLong}, no products on the belt`
    case 'hot_idle':
      return `Hot without products${forHowLong}`
    case 'eco_sleep':
      return `Asleep to save energy${forHowLong}`
    case 'standby':
      return `In standby to save energy${forHowLong}`
    case 'estop':
      return `Emergency stop pressed${forHowLong}`
    case 'offline':
      return 'No data from this machine'
    default:
      return ''
  }
}

/** Alarm for things that need someone now, warning for the rest. @param {string} alertType */
export function alertSeverity(alertType) {
  return ['estop', 'temperature', 'press_pressure', 'oil_temperature', 'pump_dry_run'].includes(alertType)
    ? 'alarm'
    : 'warning' 
}

/** What the sleep button is called for this machine. @param {string} machineType */
export function sleepName(machineType) {
  return machineType === 'furnace' ? 'Standby' : 'Eco sleep'
}
