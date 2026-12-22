// Verifies the scroll-linked 3D landing pages: the WebGL scene draws, progress follows the scrollbar
// (forwards and backwards), pinned sections stick, and nothing logs errors. Screenshots go to shots/motion/.
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = process.env.BASE || 'http://localhost:5180'
const OUT = (process.env.SHOTS || 'shots') + '/motion'
mkdirSync(OUT, { recursive: true })
const problems = []
const fail = (m) => { problems.push(m); console.log('FAIL', m) }

const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })

async function canvasInk(page) {
  // WebGL canvases can't be read back directly, so screenshot the scene and count pixels that differ
  // clearly from the page background (proves the 3D scene drew something).
  // Clip a page screenshot rather than screenshotting the element, which would scroll it into view.
  const box = await page.evaluate(() => {
    const c = document.querySelector('.scene3d canvas')
    if (!c) return null
    const r = c.getBoundingClientRect()
    const x = Math.max(0, r.left); const y = Math.max(0, r.top)
    return { x, y, width: Math.min(innerWidth, r.right) - x, height: Math.min(innerHeight, r.bottom) - y }
  })
  if (!box || box.width < 10 || box.height < 10) return -1
  const png = (await page.screenshot({ clip: box })).toString('base64')
  return page.evaluate(async (b64) => {
    const img = new Image()
    img.src = `data:image/png;base64,${b64}`
    await img.decode()
    const probe = document.createElement('canvas')
    probe.width = 200; probe.height = 120
    const ctx = probe.getContext('2d')
    ctx.drawImage(img, 0, 0, 200, 120)
    const d = ctx.getImageData(0, 0, 200, 120).data
    const bg = getComputedStyle(document.body).backgroundColor.match(/\d+/g).map(Number)
    let ink = 0
    for (let i = 0; i < d.length; i += 4) {
      if (Math.abs(d[i] - bg[0]) + Math.abs(d[i + 1] - bg[1]) + Math.abs(d[i + 2] - bg[2]) > 60) ink++
    }
    return ink / (200 * 120)
  }, png)
}

const heroP = (page) => page.evaluate(() => parseFloat(document.querySelector('.scroll-hero').style.getPropertyValue('--p')) || 0)

async function scrollTo(page, y) {
  await page.evaluate((v) => window.scrollTo({ top: v, behavior: 'instant' }), y)
  await page.waitForTimeout(1000)
}

async function checkPage(name, path, { width = 1440, height = 900, theme = 'light' } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height } })
  await ctx.addInitScript((t) => localStorage.setItem('legalai.theme', t), theme)
  const page = await ctx.newPage()
  const label = `${name}@${width}${theme === 'dark' ? '-dark' : ''}`
  page.on('console', (m) => { if (m.type() === 'error' && !/favicon/.test(m.text())) fail(`[${label}] console: ${m.text().slice(0, 240)}`) })
  page.on('pageerror', (e) => fail(`[${label}] pageerror: ${e.message.slice(0, 240)}`))

  await page.goto(BASE + path, { waitUntil: 'networkidle' })
  await page.waitForSelector('.scene3d canvas', { timeout: 15000 }).catch(() => fail(`[${label}] no 3D canvas`))
  await page.waitForTimeout(800)

  const ink0 = await canvasInk(page)
  if (ink0 <= 0.002) fail(`[${label}] 3D scene looks empty (ink ${ink0})`)
  const p0 = await heroP(page)
  await page.screenshot({ path: `${OUT}/${label}-0-top.png` })

  // The stage pins under the 64px header: pinning starts when the hero top reaches 64px and ends when its
  // bottom reaches the viewport bottom.
  const hero = await page.evaluate(() => {
    const r = document.querySelector('.scroll-hero').getBoundingClientRect()
    return { h: r.height, vh: innerHeight, top: r.top + scrollY }
  })
  const start = hero.top - 64
  const len = hero.h - hero.vh + 64
  const span = start + len
  await scrollTo(page, start + len * 0.5)
  const pMid = await heroP(page)
  const stuck = await page.evaluate(() => Math.round(document.querySelector('.scroll-hero .stage').getBoundingClientRect().top))
  if (stuck !== 64) fail(`[${label}] hero stage not pinned under the header (top ${stuck})`)
  await page.screenshot({ path: `${OUT}/${label}-1-mid.png` })

  await scrollTo(page, span)
  const pEnd = await heroP(page)
  const ink1 = await canvasInk(page)
  await page.screenshot({ path: `${OUT}/${label}-2-end.png` })

  await scrollTo(page, start + len * 0.25)
  const pBack = await heroP(page)

  if (!(p0 < 0.05 && pMid > 0.4 && pMid < 0.6 && pEnd > 0.95 && pBack > 0.15 && pBack < 0.35)) {
    fail(`[${label}] hero progress not scrubbed: top ${p0.toFixed(2)} mid ${pMid.toFixed(2)} end ${pEnd.toFixed(2)} back ${pBack.toFixed(2)}`)
  }
  if (ink1 <= 0.002) fail(`[${label}] 3D scene empty at end of hero`)

  // Walk the rest of the page; every scrub block must reach its final state and some must be mid-way somewhere.
  const total = await page.evaluate(() => document.documentElement.scrollHeight - innerHeight)
  let shot = 3
  const seenPartial = new Set()
  for (let y = span + hero.vh * 0.5; y <= total; y += hero.vh * 0.5) {
    await scrollTo(page, y)
    const partial = await page.evaluate(() => [...document.querySelectorAll('[data-scrub]')]
      .map((el, i) => [i, parseFloat(el.style.getPropertyValue('--p'))]).filter(([, p]) => p > 0.05 && p < 0.95).map(([i]) => i))
    partial.forEach((i) => seenPartial.add(i))
    if (shot < 14 && Math.round(y / hero.vh) % 1 === 0) await page.screenshot({ path: `${OUT}/${label}-${String(shot++).padStart(2, '0')}.png` })
  }
  await scrollTo(page, total)
  const states = await page.evaluate(() => [...document.querySelectorAll('[data-scrub]')].map((el) => ({
    cls: el.className.split(' ')[0], mode: el.dataset.scrub || 'enter', p: parseFloat(el.style.getPropertyValue('--p')),
  })))
  for (const s of states) {
    if ((s.mode === 'enter' || s.mode === 'pin') && !(s.p > 0.97)) fail(`[${label}] ${s.cls} (${s.mode}) ended at ${s.p}`)
  }
  if (seenPartial.size < 4) fail(`[${label}] too few blocks animated mid-way (${seenPartial.size})`)

  // Rail must actually move its cards sideways while pinned.
  const rail = await page.evaluate(async () => {
    const el = document.querySelector('.rail')
    const top = el.getBoundingClientRect().top + scrollY - 64
    const track = el.querySelector('.rail-track')
    scrollTo({ top, behavior: 'instant' }); await new Promise((r) => setTimeout(r, 700))
    const a = track.getBoundingClientRect().left
    scrollTo({ top: top + (el.offsetHeight - innerHeight) * 0.9, behavior: 'instant' }); await new Promise((r) => setTimeout(r, 700))
    const b = track.getBoundingClientRect().left
    const stage = el.querySelector('.rail-stage').getBoundingClientRect().top
    return { a, b, stage }
  })
  if (!(rail.a - rail.b > 100)) fail(`[${label}] rail did not travel (left ${rail.a} → ${rail.b})`)
  if (Math.round(rail.stage) !== 64) fail(`[${label}] rail stage not pinned (top ${rail.stage})`)
  await page.screenshot({ path: `${OUT}/${label}-rail.png` })

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  if (overflow > 1) fail(`[${label}] horizontal overflow ${overflow}px`)

  console.log(`ok ${label}: ink ${ink0.toFixed(3)}→${ink1.toFixed(3)}, hero p ${p0.toFixed(2)}/${pMid.toFixed(2)}/${pEnd.toFixed(2)}/back ${pBack.toFixed(2)}, blocks animated ${seenPartial.size}/${states.length}, rail ${Math.round(rail.a - rail.b)}px`)
  await ctx.close()
}

async function checkReducedMotion(path) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => fail(`[reduced ${path}] pageerror: ${e.message}`))
  await page.goto(BASE + path, { waitUntil: 'networkidle' })
  await page.waitForTimeout(500)
  const hidden = await page.evaluate(() => [...document.querySelectorAll('.feature, .point, .journey, .rail-card, .hero-copy, .scrub-head > *')]
    .filter((el) => parseFloat(getComputedStyle(el).opacity) < 0.99).length)
  if (hidden) fail(`[reduced ${path}] ${hidden} elements not fully visible`)
  await page.screenshot({ path: `${OUT}/reduced${path.replace(/\//g, '-') || '-home'}.png`, fullPage: true })
  console.log(`ok reduced-motion ${path || '/'}`)
  await ctx.close()
}

for (const [name, path] of [['home', '/'], ['clients', '/for-clients'], ['lawyers', '/for-lawyers']]) {
  await checkPage(name, path)
  await checkPage(name, path, { width: 390, height: 844 })
}
await checkPage('home', '/', { theme: 'dark' })
for (const path of ['/', '/for-clients', '/for-lawyers']) await checkReducedMotion(path)

await browser.close()
console.log(problems.length ? `\n${problems.length} PROBLEM(S)\n${problems.join('\n')}` : '\nMOTION OK')
process.exit(problems.length ? 1 : 0)
