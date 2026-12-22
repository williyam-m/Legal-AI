// Visits every page as guest, lawyer and client; records console errors, failed requests and screenshots.
import { chromium } from 'playwright'
import fs from 'node:fs'

const BASE = process.env.BASE || 'http://localhost:5181'
const OUT = process.env.SHOTS || new URL('./shots', import.meta.url).pathname
fs.mkdirSync(OUT, { recursive: true })
const problems = []

async function watch(page, label) {
  page.on('console', (m) => { if (m.type() === 'error' && !/favicon|WebSocket/.test(m.text())) problems.push(`[${label}] console: ${m.text().slice(0, 300)}`) })
  page.on('pageerror', (e) => problems.push(`[${label}] pageerror: ${e.message.slice(0, 300)}`))
  page.on('response', (r) => { if (r.status() === 404 || r.status() === 429) problems.push(`[${label}] ${r.status()} ${r.url()}`); if (r.url().includes('/api/') && r.status() >= 500) problems.push(`[${label}] ${r.status()} ${r.url()}`) })
}

async function shot(page, name, { full = false } = {}) {
  console.log('shot', name)
  await page.waitForTimeout(700)
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: full })
}

async function signIn(page, email) {
  await page.goto(`${BASE}/signin`)
  await page.fill('input[type=email]', email)
  await page.fill('input[type=password]', 'Demo@1234')
  await page.click('button:has-text("Sign in")')
  await page.waitForURL(/\/(lawyer|client)/, { timeout: 15000 })
}

const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] })
try {
  // guest
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 860 } })
  const g = await ctx.newPage(); await watch(g, 'guest')
  for (const [path, name] of [['/', 'home'], ['/for-clients', 'for-clients'], ['/for-lawyers', 'for-lawyers'], ['/lawyers', 'directory'], ['/guides', 'guides'], ['/signin', 'signin'], ['/signup', 'signup']]) {
    await g.goto(BASE + path, { waitUntil: 'networkidle' })
    await g.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { window.scrollTo({ top: y, behavior: 'instant' }); await new Promise((r) => setTimeout(r, 120)) } window.scrollTo({ top: 0, behavior: 'instant' }) })
    await shot(g, `guest-${name}`, { full: path !== '/signin' && path !== '/signup' })
  }
  await g.goto(`${BASE}/lawyers`, { waitUntil: 'networkidle' })
  await g.click('.lawyer-card >> nth=0'); await g.waitForURL(/lawyers\/adv-/); await shot(g, 'guest-lawyer-profile')
  await g.goto(`${BASE}/guides`, { waitUntil: 'networkidle' }); await g.click('.card-link >> nth=0'); await shot(g, 'guest-guide')
  await ctx.close()

  // lawyer
  const lc = await browser.newContext({ viewport: { width: 1360, height: 860 }, permissions: ['microphone'] })
  const l = await lc.newPage(); await watch(l, 'lawyer')
  await signIn(l, 'karthik.subramanian@demo.legalai.in')
  for (const [path, name] of [['/lawyer', 'home'], ['/lawyer/requests', 'requests'], ['/lawyer/clients', 'clients'], ['/lawyer/team', 'team'], ['/lawyer/cases', 'cases'], ['/lawyer/tasks', 'tasks'], ['/lawyer/tasks?view=hearings', 'prep'], ['/lawyer/calendar', 'calendar'], ['/lawyer/messages', 'messages'], ['/lawyer/calls', 'calls'], ['/lawyer/documents', 'documents'], ['/lawyer/assistant', 'assistant'], ['/lawyer/assistant?tab=reminders', 'assistant-reminders'], ['/lawyer/assistant?tab=activity', 'assistant-activity'], ['/lawyer/guides', 'guides'], ['/lawyer/profile', 'profile'], ['/lawyer/drafts', 'drafts'], ['/lawyer/drafts/new', 'drafts-new'], ['/lawyer/review', 'review'], ['/lawyer/research', 'research']]) {
    await l.goto(BASE + path, { waitUntil: 'networkidle' }); await shot(l, `lawyer-${name}`)
  }
  await l.goto(`${BASE}/lawyer/cases`, { waitUntil: 'networkidle' }); await l.click('.card-link >> nth=0'); await l.waitForURL(/cases\/[0-9a-f-]{36}/); await shot(l, 'lawyer-case')
  for (const t of ['Hearings', 'Tasks', 'Documents', 'Notes', 'Timeline', 'Search']) { await l.click(`.tabs button:has-text("${t}")`); await shot(l, `lawyer-case-${t.toLowerCase()}`) }
  await l.goto(`${BASE}/lawyer/clients`, { waitUntil: 'networkidle' }); await l.click('tr.clickable >> nth=0'); await shot(l, 'lawyer-client')
  // Handover: the dialog shows what moves and who can take over (support staff included); nothing is submitted.
  await l.click('.page-head button:has-text("Hand over")'); await l.waitForSelector('.modal .pick-row', { timeout: 10000 })
    .catch(() => problems.push('[lawyer] handover dialog lists no colleagues'))
  if (!(await l.locator('.modal .pick-row:has-text("Support team")').count())) problems.push('[lawyer] handover dialog does not offer the support team')
  await shot(l, 'lawyer-handover'); await l.click('.modal button:has-text("Cancel")')
  if (!(await l.locator('.page-head button:has-text("Video")').count())) problems.push('[lawyer] client page has no video call button')
  await l.goto(`${BASE}/lawyer/team?tab=history`, { waitUntil: 'networkidle' }); await l.click('.tabs button:has-text("Handover history")'); await shot(l, 'lawyer-team-history')
  // Calendar opens on the month view; the agenda is the second option. Only the copy button shares the private feed link.
  await l.goto(`${BASE}/lawyer/calendar`, { waitUntil: 'networkidle' })
  const views = await l.locator('.segmented button').allTextContents()
  if (views[0] !== 'Month' || views[1] !== 'Agenda') problems.push(`[lawyer] calendar views in the wrong order: ${views.join(', ')}`)
  if (!(await l.locator('.cal-grid').count())) problems.push('[lawyer] calendar does not open on the month view')
  if (await l.evaluate(() => document.body.innerText.includes('/api/calendar/feed/') || [...document.querySelectorAll('input')].some((i) => i.value.includes('/calendar/feed/')))) problems.push('[lawyer] calendar shows the private feed link')
  await l.click('.segmented button:has-text("Agenda")'); await shot(l, 'lawyer-calendar-agenda')
  // AI bar
  await l.goto(`${BASE}/lawyer`, { waitUntil: 'networkidle' })
  await l.click('.ai-fab'); await l.click('.ai-suggest button >> nth=0')
  await l.waitForSelector('.ai-msg.bot .prose', { timeout: 120000 }); await l.waitForTimeout(4000); await shot(l, 'lawyer-aibar')
  // AI bar dictation: the mic button toggles - press to talk, press again to stop
  const mic = l.locator('.ai-panel .composer button[aria-label="Speak"]')
  if (await mic.count()) {
    await mic.click()
    const stopBtn = l.locator('.ai-panel .composer button[aria-label="Stop recording"]')
    // Opening the microphone can take a moment ("Cancel recording" meanwhile); wait for the recording state.
    await stopBtn.waitFor({ timeout: 8000 }).catch(() => {})
    if (!(await stopBtn.count())) problems.push(`[lawyer] dictation did not start (${(await l.locator('.ai-panel .composer button').evaluateAll((bs) => bs.map((x) => x.getAttribute('aria-label')))).join(', ')})`)
    else {
      await stopBtn.click()
      await l.waitForFunction(() => !document.querySelector('.ai-panel button[aria-label="Stop recording"]'), null, { timeout: 3000 })
        .catch(() => problems.push('[lawyer] dictation could not be stopped from the mic button'))
    }
  }
  // Read aloud: the speaker button stops the voice while it is still loading and while it is playing.
  await l.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play = function patched() { (window.__media ||= new Set()).add(this); return play.call(this) }
  })
  await l.goto(`${BASE}/lawyer/guides`, { waitUntil: 'networkidle' }); await l.click('.card-link >> nth=0'); await l.waitForSelector('button[aria-label="Read aloud"]')
  const audible = () => l.evaluate(() => [...(window.__media || [])].some((a) => !a.paused && !a.ended) || !!window.speechSynthesis?.speaking)
  const readBtn = l.locator('button[aria-label="Read aloud"], button[aria-label="Stop reading"]').first()
  await readBtn.click() // starts downloading the voice
  await l.waitForTimeout(150)
  if ((await readBtn.getAttribute('aria-label')) !== 'Stop reading') problems.push('[lawyer] read aloud: button does not offer Stop while the voice loads')
  await readBtn.click()
  await l.waitForTimeout(8000) // long enough for the voice to arrive
  if (await audible()) problems.push('[lawyer] read aloud: voice still played after stopping during loading')
  if ((await readBtn.getAttribute('aria-label')) !== 'Read aloud') problems.push('[lawyer] read aloud: button stuck on Stop')
  await readBtn.click()
  const started = await l.waitForFunction(() => [...(window.__media || [])].some((a) => !a.paused && !a.ended) || !!window.speechSynthesis?.speaking, null, { timeout: 60000 }).then(() => true).catch(() => false)
  if (!started) problems.push('[lawyer] read aloud: voice never started')
  else {
    await readBtn.click()
    await l.waitForTimeout(1500)
    if (await audible()) problems.push('[lawyer] read aloud: voice kept playing after Stop')
    if ((await readBtn.getAttribute('aria-label')) !== 'Read aloud') problems.push('[lawyer] read aloud: button stuck on Stop after playing')
  }
  // dark mode
  await l.click('button[aria-label="Toggle dark mode"]'); await l.goto(`${BASE}/lawyer`, { waitUntil: 'networkidle' }); await shot(l, 'lawyer-home-dark')
  await l.click('button[aria-label="Toggle dark mode"]')
  await lc.close()

  // client
  const cc = await browser.newContext({ viewport: { width: 1360, height: 860 } })
  const c = await cc.newPage(); await watch(c, 'client')
  await signIn(c, 'ravi.kumar@demo.legalai.in')
  for (const [path, name] of [['/client', 'home'], ['/client/find-lawyer', 'find'], ['/client/lawyers', 'lawyers'], ['/client/cases', 'cases'], ['/client/tasks', 'tasks'], ['/client/tasks?view=hearings', 'prep'], ['/client/calendar', 'calendar'], ['/client/messages', 'messages'], ['/client/documents', 'documents'], ['/client/guides', 'guides'], ['/client/settings', 'settings']]) {
    await c.goto(BASE + path, { waitUntil: 'networkidle' }); await shot(c, `client-${name}`)
  }
  await c.goto(`${BASE}/client/cases`, { waitUntil: 'networkidle' }); await c.click('.card-link >> nth=0'); await shot(c, 'client-case')
  await c.goto(`${BASE}/client/lawyers`, { waitUntil: 'networkidle' }); await c.click('button:has-text("Book a meeting")'); await c.waitForSelector('.slot'); await shot(c, 'client-book')
  await cc.close()

  // support staff: the same practice workspace, without a public directory profile
  const sc = await browser.newContext({ viewport: { width: 1360, height: 860 } })
  const st = await sc.newPage(); await watch(st, 'staff')
  await signIn(st, 'meera.support@demo.legalai.in')
  if (!st.url().includes('/lawyer')) problems.push(`[staff] signed in to ${st.url()}`)
  for (const [path, name] of [['/lawyer', 'home'], ['/lawyer/clients', 'clients'], ['/lawyer/team', 'team'], ['/lawyer/messages', 'messages'], ['/lawyer/calls', 'calls'], ['/lawyer/account', 'account']]) {
    await st.goto(BASE + path, { waitUntil: 'networkidle' }); await shot(st, `staff-${name}`)
  }
  if (await st.locator('.sidebar a[href="/lawyer/profile"]').count()) problems.push('[staff] sees the lawyer profile page in the menu')
  await sc.close()

  // mobile
  const mc = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const m = await mc.newPage(); await watch(m, 'mobile')
  await m.goto(BASE, { waitUntil: 'networkidle' }); await shot(m, 'mobile-home')
  await signIn(m, 'ravi.kumar@demo.legalai.in'); await shot(m, 'mobile-client-home')
  await m.goto(`${BASE}/client/messages`, { waitUntil: 'networkidle' }); await shot(m, 'mobile-messages')
  await mc.close()
} catch (e) {
  problems.push(`FATAL: ${e.message.split('\n').filter((x) => x.trim()).slice(0, 6).join(' | ')}`)
} finally {
  await browser.close()
}
console.log(problems.length ? problems.join('\n') : 'NO PROBLEMS')
process.exitCode = problems.length ? 1 : 0
