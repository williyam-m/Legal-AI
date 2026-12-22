import { useLayoutEffect, useRef } from 'react'

/*
 * Scroll-linked ("scrubbed") animation engine.
 *
 * One passive scroll listener and one requestAnimationFrame loop drive every registered element.
 * Each element gets a progress value 0 → 1 derived from its position in the viewport; values are lightly
 * smoothed so wheel steps feel continuous, and they move backwards when the user scrolls back up.
 *
 * Modes:
 *   enter    0 when the element's top reaches the bottom of the viewport, 1 after it has travelled
 *            `span` viewport heights (default 0.6). Good for things sliding into place.
 *   through  0 when the element enters at the bottom, 1 when it leaves at the top.
 *   leave    0 while the element's top is at the viewport top, 1 when its bottom reaches the viewport top.
 *   pin      For tall sections with a sticky child: 0 when the section top reaches `offset` (sticky top, e.g. a
 *            fixed header height; `data-offset`), 1 when the section's end reaches the viewport bottom.
 *
 * CSS usage: put `data-scrub="<mode>"` (and optionally `data-span`) on an element and call `useScrollScenes()`.
 * The element receives `--p` (linear) and `--e` (eased) custom properties to use in transforms.
 * JS usage: `useScrub(ref, { mode }, (p) => …)` calls back with the smoothed progress.
 */

const clamp = (v) => (v < 0 ? 0 : v > 1 ? 1 : v)
export const easeOut = (t) => 1 - (1 - t) ** 3
export const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
const SMOOTHING = 0.18
const SETTLED = 0.0004

const entries = new Set()
let frame = 0
let previousTime = null
let listening = false
const reduced = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function target(entry, vh) {
  const r = entry.el.getBoundingClientRect()
  switch (entry.mode) {
    case 'pin': return clamp((entry.offset - r.top) / Math.max(1, r.height - vh + entry.offset))
    case 'through': return clamp((vh - r.top) / (vh + r.height))
    case 'leave': return clamp(-r.top / Math.max(1, r.height))
    default: return clamp((vh - r.top) / (vh * entry.span))
  }
}

function apply(entry, p) {
  entry.p = p
  if (entry.css) {
    entry.el.style.setProperty('--p', p.toFixed(4))
    entry.el.style.setProperty('--e', easeOut(p).toFixed(4))
  }
  if (entry.onUpdate) entry.onUpdate(p)
}

function tick(now) {
  frame = 0
  const vh = window.innerHeight
  const instant = reduced()
  // Match the 60 Hz response even when WebGL frames are slow or the display is 120 Hz.
  const elapsed = previousTime == null ? 1000 / 60 : Math.max(0, now - previousTime)
  const weight = 1 - (1 - SMOOTHING) ** (elapsed * 60 / 1000)
  let moving = false
  // Read every bounding box before writing CSS variables to avoid forced layout per element.
  for (const entry of entries) entry.goal = target(entry, vh)
  for (const entry of entries) {
    const goal = entry.goal
    const diff = goal - entry.p
    if (Math.abs(diff) < SETTLED || instant) {
      if (entry.p !== goal) apply(entry, goal)
      continue
    }
    apply(entry, entry.p + diff * weight)
    moving = true
  }
  previousTime = moving ? now : null
  if (moving) frame = requestAnimationFrame(tick)
}

const request = () => { if (!frame) frame = requestAnimationFrame(tick) }

function listen() {
  if (listening) return
  listening = true
  window.addEventListener('scroll', request, { passive: true })
  window.addEventListener('resize', request)
}

function unlisten() {
  if (!listening || entries.size) return
  listening = false
  cancelAnimationFrame(frame)
  previousTime = null
  frame = 0
  window.removeEventListener('scroll', request)
  window.removeEventListener('resize', request)
}

/** Register an element; returns an unregister function. Starts at its true position (no initial tween). */
export function registerScrub(el, { mode = 'enter', span = 0.6, offset, css = false, onUpdate } = {}) {
  const entry = { el, mode, span, offset: offset ?? (Number(el.dataset.offset) || 0), css, onUpdate, p: 0 }
  apply(entry, target(entry, window.innerHeight))
  entries.add(entry)
  listen()
  return () => { entries.delete(entry); unlisten() }
}

/** Drive every `[data-scrub]` element currently on the page via CSS custom properties. */
export function useScrollScenes(deps = []) {
  useLayoutEffect(() => {
    const offs = Array.from(document.querySelectorAll('[data-scrub]')).map((el) => registerScrub(el, {
      mode: el.dataset.scrub || 'enter', span: Number(el.dataset.span) || 0.6, css: true,
    }))
    return () => offs.forEach((off) => off())
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
}

/** Call `onUpdate(progress)` as the element referenced by `ref` scrolls. The latest callback is always used. */
export function useScrub(ref, { mode = 'enter', span = 0.6 } = {}, onUpdate) {
  const fn = useRef(onUpdate)
  fn.current = onUpdate
  useLayoutEffect(() => {
    if (!ref.current) return undefined
    return registerScrub(ref.current, { mode, span, onUpdate: (p) => fn.current?.(p) })
  }, [ref, mode, span])
}
