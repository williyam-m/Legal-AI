// Dates are shown in Indian Standard Time (fixed +05:30, no daylight saving) whatever the device zone.
const OFFSET = 330 * 60 * 1000
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const DAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

const toDate = (v) => (v instanceof Date ? v : new Date(v))

/** Calendar fields of an instant in IST. */
export function ist(v) {
  const s = new Date(toDate(v).getTime() + OFFSET)
  return {
    y: s.getUTCFullYear(), m: s.getUTCMonth(), d: s.getUTCDate(),
    h: s.getUTCHours(), min: s.getUTCMinutes(), wd: s.getUTCDay(),
  }
}

/** The instant of a wall-clock time in IST. */
export function istInstant(y, m, d, h = 0, min = 0) {
  return new Date(Date.UTC(y, m, d, h, min) - OFFSET)
}

export const istToday = () => { const t = ist(new Date()); return istInstant(t.y, t.m, t.d) }
export const addDays = (date, n) => new Date(toDate(date).getTime() + n * 86400000)
export const dayKey = (v) => { const t = ist(v); return `${t.y}-${String(t.m + 1).padStart(2, '0')}-${String(t.d).padStart(2, '0')}` }
export const sameDay = (a, b) => dayKey(a) === dayKey(b)

export function fmtTime(v) {
  if (!v) return ''
  const { h, min } = ist(v)
  const hh = h % 12 || 12
  return `${hh}:${String(min).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`
}

export function fmtDate(v, { weekday = true, year } = {}) {
  if (!v) return ''
  const t = ist(v)
  const showYear = year ?? t.y !== ist(new Date()).y
  return `${weekday ? `${DAYS[t.wd]}, ` : ''}${t.d} ${MONTHS[t.m]}${showYear ? ` ${t.y}` : ''}`
}

export const fmtDateTime = (v) => (v ? `${fmtDate(v)}, ${fmtTime(v)}` : '')
export const fmtDayLong = (v) => { const t = ist(v); return `${DAYS_LONG[t.wd]}, ${t.d} ${MONTHS_LONG[t.m]}` }
export const monthLabel = (v) => { const t = ist(v); return `${MONTHS_LONG[t.m]} ${t.y}` }
export const weekdayShort = (v) => DAYS[ist(v).wd]

export function relativeDay(v) {
  const diff = Math.round((istInstantOf(v) - istToday()) / 86400000)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Tomorrow'
  if (diff === -1) return 'Yesterday'
  if (diff > 1 && diff < 7) return DAYS_LONG[ist(v).wd]
  return fmtDate(v)
}
function istInstantOf(v) { const t = ist(v); return istInstant(t.y, t.m, t.d) }

export function timeAgo(v) {
  if (!v) return ''
  const s = Math.round((Date.now() - toDate(v).getTime()) / 1000)
  if (s < 45) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  if (s < 7 * 86400) return `${Math.round(s / 86400)} d ago`
  return fmtDate(v)
}

export function untilText(v) {
  const s = Math.round((toDate(v).getTime() - Date.now()) / 1000)
  if (s <= 0) return 'now'
  if (s < 3600) return `in ${Math.max(1, Math.round(s / 60))} min`
  if (s < 86400) return `in ${Math.round(s / 3600)} h`
  const d = Math.round(s / 86400)
  return `in ${d} day${d > 1 ? 's' : ''}`
}

/** `YYYY-MM-DD` and `HH:MM` (IST) for form inputs. */
export function toInputs(v) {
  const t = ist(v)
  return {
    date: `${t.y}-${String(t.m + 1).padStart(2, '0')}-${String(t.d).padStart(2, '0')}`,
    time: `${String(t.h).padStart(2, '0')}:${String(t.min).padStart(2, '0')}`,
  }
}

/** ISO string with the IST offset from form inputs. */
export const fromInputs = (date, time = '00:00') => `${date}T${time}:00+05:30`

export const inr = (n) => (n == null ? '' : `₹${Number(n).toLocaleString('en-IN')}`)

export function duration(seconds) {
  if (!seconds) return '0:00'
  const m = Math.floor(seconds / 60)
  return `${m}:${String(seconds % 60).padStart(2, '0')}`
}

export function fileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`
