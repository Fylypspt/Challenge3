// Turns numbers and times into the text the dashboard shows, like "2 400" or "3 min".

const THIN_SPACE = ' '
const LOCALE = 'en-GB'

/**
 * @param {number | null | undefined} value
 * @param {number} decimals
 */
export function formatNumber(value, decimals = 0) {
  if (value == null || !Number.isFinite(value)) return '–'
  const rounded = Math.abs(value).toFixed(decimals)
  const [whole, fraction] = rounded.split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, THIN_SPACE)
  const sign = value < 0 && Number(rounded) !== 0 ? '-' : ''
  return sign + grouped + (fraction ? `.${fraction}` : '')
}

/** @param {number | null | undefined} kwh */
export function formatEnergy(kwh) {
  if (kwh == null) return '–'
  if (kwh < 1) return formatNumber(kwh, 2)
  if (kwh < 100) return formatNumber(kwh, 1)
  return formatNumber(kwh, 0)
}

/** @param {number | null | undefined} watts */
export function formatPower(watts) {
  if (watts == null) return '–'
  return formatNumber(watts, watts < 10 ? 1 : 0)
}

/** @param {number | null | undefined} euros */
export function formatMoney(euros) {
  return formatNumber(euros, 2)
}

/** @param {number} seconds */
export function formatDuration(seconds) {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} h ${rest} min` : `${hours} h`
}

/** @param {number} time */
export function formatDate(time) {
  return new Date(time).toLocaleDateString(LOCALE, { weekday: 'long', day: 'numeric', month: 'long' })
}

/** @param {number | string} time */
export function formatClock(time) {
  return new Date(time).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' })
}

/** The local date as YYYY-MM-DD, the format the backend wants. @param {Date} date */
export function isoDay(date) {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** @param {number | string} time */
export function isToday(time) {
  return new Date(time).toDateString() === new Date().toDateString()
}

/** "10:02" for today, "12 Nov, 10:02" for other days. @param {number | string} time */
export function formatWhen(time) {
  if (isToday(time)) return formatClock(time)
  const day = new Date(time).toLocaleDateString(LOCALE, { day: 'numeric', month: 'short' })
  return `${day}, ${formatClock(time)}`
}

/** @param {number | string} time */
export function formatClockSeconds(time) {
  return new Date(time).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** Midnight a number of days ago. @param {number} daysBack */
export function startOfDay(daysBack = 0) {
  const date = new Date()
  date.setHours(0, 0, 0, 0)
  date.setDate(date.getDate() - daysBack)
  return date
}

/** A round number just above `value`, for the top of a chart. @param {number} value */
export function niceCeiling(value) {
  if (value <= 0) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (step * magnitude >= value) return step * magnitude
  }
  return 10 * magnitude
}

/**
 * "12% more than in October", or null when there is nothing to compare with.
 * @param {number} value
 * @param {number | null} previous
 * @param {string} what for example "in October" or "yesterday"
 */
export function compareText(value, previous, what) {
  if (!previous) return null
  const percent = Math.round(((value - previous) / previous) * 100)
  if (percent === 0) return `the same as ${what}`
  return `${Math.abs(percent)}% ${percent < 0 ? 'less' : 'more'} than ${what}`
}
