// Responsive layout check with very long content. Every user-entered text in API responses (names, titles,
// subjects, locations, notes, emails...) is stretched in the browser - with long unbroken words - and each page
// is checked on desktop and mobile for content that pushes the page sideways or spills out of its card.
// Nothing is written to the database.   BASE=http://localhost:5180 node overflow.mjs
import { chromium } from 'playwright'

const BASE = process.env.BASE || 'http://localhost:5181'
const problems = []

const LONG_WORD = 'Supercalifragilisticexpialidocious-OriginalApplicationNo.123456789-ChennaiPrincipalBench'
const TAIL = 'with a long tail of ordinary words that keeps going well past the width of any card on the page'
const KEYS = new Set([
  'title', 'subject', 'description', 'location', 'summary', 'purpose', 'case_title', 'with_name', 'full_name', 'name',
  'headline', 'body', 'court_name', 'client_name', 'note', 'message', 'opposing_party', 'filename', 'case_number',
  'reason', 'decline_reason', 'comment', 'instructions', 'email', 'stage_note', 'outcome_notes', 'court_hall', 'judge',
])
const stretch = (k, v) => (k === 'email' ? `averyveryverylongemailaddressfortesting.${v}` : `${v} ${LONG_WORD} ${TAIL}`)
function mutate(x) {
  if (Array.isArray(x)) return x.map(mutate)
  if (x && typeof x === 'object') {
    const out = {}
    for (const [k, v] of Object.entries(x)) out[k] = typeof v === 'string' && v && KEYS.has(k) ? stretch(k, v) : mutate(v)
    return out
  }
  return x
}

async function stretchApi(ctx) {
  await ctx.route('**/api/**', async (route) => {
    const req = route.request()
    if ((req.method() !== 'GET' && !req.url().endsWith('/tasks/search')) || req.url().includes('/files/')) return route.continue()
    const res = await route.fetch()
    if (!(res.headers()['content-type'] || '').includes('application/json')) return route.fulfill({ response: res })
    try { return route.fulfill({ response: res, json: mutate(await res.json()) }) } catch { return route.fulfill({ response: res }) }
  })
}

// Content that escapes the viewport or its card / list row / modal, ignoring anything inside a scroll or clip box.
const inspect = () => {
  const W = document.documentElement.clientWidth
  const found = []
  const say = (el, why) => {
    const cls = typeof el.className === 'string' ? el.className.trim().split(/\s+/).slice(0, 3).join('.') : ''
    found.push(`${why}: <${el.tagName.toLowerCase()}${cls ? `.${cls}` : ''}> "${(el.textContent || '').trim().slice(0, 40)}"`)
  }
  if (document.documentElement.scrollWidth > W + 1) say(document.documentElement, `page scrolls sideways by ${document.documentElement.scrollWidth - W}px`)
  const BOX = '.card, .modal, .list-item, .agenda-ev, .bubble, .ai-panel, .drawer, .notice, .stat, .cal-cell'
  for (const el of document.querySelectorAll('.page *, .modal *, .ai-panel *, .topbar *, .sidebar *')) {
    const r = el.getBoundingClientRect()
    if (r.width < 1 || r.height < 1) continue
    let free = true
    for (let p = el; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p)
      if (p !== el && /(auto|scroll|hidden|clip)/.test(s.overflowX)) { free = false; break }
      if (s.position === 'absolute' || s.position === 'fixed') { if (p === el || !p.matches(BOX)) { free = false; break } }
      if (p.matches?.(BOX) && p !== el) break
    }
    if (!free) continue
    if (r.right > W + 1) { say(el, 'off screen'); continue }
    const box = el.parentElement?.closest(BOX)
    if (box && r.right > box.getBoundingClientRect().right + 2) say(el, `spills out of .${box.className.split(' ')[0]}`)
  }
  return [...new Set(found)].slice(0, 8)
}

async function check(page, label) {
  await page.waitForTimeout(500)
  const found = await page.evaluate(inspect)
  for (const f of found) problems.push(`[${label}] ${f}`)
  console.log(found.length ? 'FAIL ' : 'ok   ', label)
}

async function signIn(page, email) {
  await page.goto(`${BASE}/signin`)
  await page.fill('input[type=email]', email)
  await page.fill('input[type=password]', 'Demo@1234')
  await page.click('button:has-text("Sign in")')
  await page.waitForURL(/\/(lawyer|client)/, { timeout: 20000 })
}

const LAWYER = ['/lawyer', '/lawyer/requests', '/lawyer/clients', '/lawyer/cases', '/lawyer/tasks', '/lawyer/tasks?view=hearings', '/lawyer/calendar', '/lawyer/messages',
  '/lawyer/contracts', '/lawyer/workflows', '/lawyer/dispatches', '/lawyer/cases?view=docket',
  '/lawyer/calls', '/lawyer/documents', '/lawyer/drafts', '/lawyer/drafts/new', '/lawyer/review', '/lawyer/research',
  '/lawyer/assistant', '/lawyer/assistant?tab=reminders', '/lawyer/assistant?tab=activity', '/lawyer/guides', '/lawyer/profile']
const CLIENT = ['/client', '/client/find-lawyer', '/client/lawyers', '/client/cases', '/client/tasks', '/client/tasks?view=hearings', '/client/calendar', '/client/messages',
  '/client/documents', '/client/drafts', '/client/guides', '/client/settings']

const browser = await chromium.launch()
try {
  for (const [vw, vh, tag] of [[1360, 860, 'desktop'], [390, 844, 'mobile']]) {
    // public pages
    const gctx = await browser.newContext({ viewport: { width: vw, height: vh }, isMobile: tag === 'mobile', hasTouch: tag === 'mobile' })
    await stretchApi(gctx)
    const g = await gctx.newPage()
    for (const path of ['/lawyers', '/guides']) {
      await g.goto(BASE + path, { waitUntil: 'networkidle' }); await check(g, `${tag} guest ${path}`)
      if (await g.locator('.lawyer-card, .card-link').count()) {
        await g.click(path === '/lawyers' ? '.lawyer-card >> nth=0' : '.card-link >> nth=0'); await g.waitForLoadState('networkidle')
        await check(g, `${tag} guest ${path} detail`)
      }
    }
    await gctx.close()

    for (const [email, paths, who] of [['karthik.subramanian@demo.legalai.in', LAWYER, 'lawyer'], ['ravi.kumar@demo.legalai.in', CLIENT, 'client']]) {
      const ctx = await browser.newContext({ viewport: { width: vw, height: vh }, isMobile: tag === 'mobile', hasTouch: tag === 'mobile' })
      const page = await ctx.newPage()
      page.on('pageerror', (e) => problems.push(`[${tag} ${who}] pageerror: ${e.message.slice(0, 200)}`))
      await signIn(page, email)
      await stretchApi(ctx)
      for (const path of paths) {
        await page.goto(BASE + path, { waitUntil: 'networkidle' })
        await check(page, `${tag} ${who} ${path}`)
      }
      // calendar: agenda view and an event
      await page.goto(`${BASE}/${who}/calendar`, { waitUntil: 'networkidle' })
      await page.click('.segmented button:has-text("Agenda")')
      await check(page, `${tag} ${who} calendar agenda`)
      if (await page.locator('.agenda-ev').count()) {
        await page.click('.agenda-ev >> nth=0'); await page.waitForSelector('.modal')
        await check(page, `${tag} ${who} calendar event`)
        await page.keyboard.press('Escape')
      }
      // first case, and (lawyer) first client
      await page.goto(`${BASE}/${who}/cases`, { waitUntil: 'networkidle' })
      if (await page.locator('.card-link').count()) {
        await page.click('.card-link >> nth=0'); await page.waitForURL(/cases\/[0-9a-f-]{36}/); await page.waitForLoadState('networkidle')
        await check(page, `${tag} ${who} case`)
        for (const t of ['Hearings', 'Tasks', 'Documents', 'Notes', 'Timeline']) {
          const tab = page.locator(`.tabs button:has-text("${t}")`)
          if (await tab.count()) { await tab.first().click(); await check(page, `${tag} ${who} case ${t.toLowerCase()}`) }
        }
      }
      if (who === 'lawyer') {
        await page.goto(`${BASE}/lawyer/clients`, { waitUntil: 'networkidle' })
        if (await page.locator('tr.clickable').count()) { await page.click('tr.clickable >> nth=0'); await page.waitForLoadState('networkidle'); await check(page, `${tag} lawyer client`) }
        // first draft and first review result, when there are any
        for (const [list, re, name] of [['/lawyer/drafts', /^\/lawyer\/drafts\/[0-9a-f-]{36}$/, 'draft'], ['/lawyer/review', /^\/lawyer\/review\/[0-9a-f-]{36}$/, 'review result']]) {
          await page.goto(BASE + list, { waitUntil: 'networkidle' })
          const href = await page.evaluate((src) => [...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')).find((h) => new RegExp(src).test(h)), re.source)
          if (href) { await page.goto(BASE + href, { waitUntil: 'networkidle' }); await check(page, `${tag} lawyer ${name}`) }
        }
      }
      await page.goto(`${BASE}/${who === 'lawyer' ? 'lawyer/guides' : 'client/find-lawyer'}`, { waitUntil: 'networkidle' })
      if (await page.locator('.card-link, .lawyer-card').count()) {
        await page.click('.card-link >> nth=0').catch(() => page.click('.lawyer-card >> nth=0'))
        await page.waitForLoadState('networkidle'); await check(page, `${tag} ${who} ${who === 'lawyer' ? 'guide' : 'lawyer profile'}`)
      }
      // an open conversation
      await page.goto(`${BASE}/${who}/messages`, { waitUntil: 'networkidle' })
      if (tag === 'mobile' && await page.locator('.conv-item').count()) { await page.click('.conv-item >> nth=0'); await page.waitForTimeout(500) }
      await check(page, `${tag} ${who} conversation`)
      await ctx.close()
    }
  }
} catch (e) {
  problems.push(`FATAL: ${e.message.split('\n').filter((l) => l.trim()).slice(0, 6).join(' | ')}`)
} finally {
  await browser.close()
}
console.log(problems.length ? `\n${problems.join('\n')}` : '\nNO OVERFLOW')
process.exitCode = problems.length ? 1 : 0
