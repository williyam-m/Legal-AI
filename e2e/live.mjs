// Two real browsers: live chat, a peer-to-peer voice call, and an assistant-answered call.
import { chromium } from 'playwright'

const BASE = process.env.BASE || 'http://localhost:5181'
const problems = []
const ok = (m) => console.log('ok   ', m)
const fail = (m) => { problems.push(m); console.log('FAIL ', m) }

const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'] })
async function session(email) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 820 }, permissions: ['microphone'] })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => fail(`[${email}] pageerror ${e.message}`))
  await page.goto(`${BASE}/signin`)
  await page.fill('input[type=email]', email)
  await page.fill('input[type=password]', 'Demo@1234')
  await page.click('button:has-text("Sign in")')
  await page.waitForURL(/\/(lawyer|client)/)
  return page
}

try {
  const lawyer = await session('karthik.subramanian@demo.legalai.in')
  const client = await session('ravi.kumar@demo.legalai.in')
  // lawyer is online and available -> humans talk directly
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("Available")')
  await lawyer.goto(`${BASE}/lawyer/messages`); await lawyer.waitForSelector('.thread-head')
  await client.goto(`${BASE}/client/messages`); await client.waitForSelector('.thread-head')
  await client.waitForSelector('.thread-head:has-text("Online")', { timeout: 15000 }).then(() => ok('presence: client sees lawyer online')).catch(() => fail('presence not shown'))

  const text = `Live test ${Date.now()}`
  await client.fill('.composer textarea', text); await client.keyboard.press('Enter')
  await lawyer.waitForSelector(`.bubble:has-text("${text}")`, { timeout: 10000 }).then(() => ok('lawyer received message live')).catch(() => fail('message not delivered live'))
  await client.waitForSelector('.bubble-meta:has-text("Seen")', { timeout: 10000 }).then(() => ok('read receipt')).catch(() => fail('no read receipt'))
  await lawyer.fill('.composer textarea', 'Got it, Ravi.'); await lawyer.keyboard.press('Enter')
  await client.waitForSelector('.bubble:has-text("Got it, Ravi.")', { timeout: 10000 }).then(() => ok('client received reply live')).catch(() => fail('reply not delivered'))

  // peer-to-peer call: client -> lawyer
  await client.click('button[aria-label="Call"]')
  await lawyer.waitForSelector('.incoming-card', { timeout: 15000 }).then(() => ok('incoming call shown')).catch(() => fail('no incoming call'))
  await lawyer.click('.incoming-card button:has-text("Answer")')
  const live = async (p) => p.waitForFunction(() => /\d+:\d\d/.test(document.querySelector('.call-overlay .state')?.textContent || ''), null, { timeout: 30000 })
  await Promise.all([live(client), live(lawyer)]).then(() => ok('peer-to-peer audio connected')).catch(() => fail('call did not connect'))
  await client.waitForTimeout(3000)
  const stats = await lawyer.evaluate(() => { const a = document.querySelector('audio'); return !!(a && a.srcObject && a.srcObject.getAudioTracks().length) })
  stats ? ok('remote audio track playing') : fail('no remote audio')
  await lawyer.click('button[aria-label="End call"]')
  await client.waitForFunction(() => !document.querySelector('.call-overlay'), null, { timeout: 15000 }).then(() => ok('hang-up reaches the other side')).catch(() => fail('call did not end for client'))

  // lawyer goes "In court" -> assistant takes the call
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("In court")'); await lawyer.waitForTimeout(800)
  await client.reload(); await client.waitForSelector('.thread-head')
  await client.click('button[aria-label="Call"]')
  await client.waitForSelector('.call-overlay .who', { timeout: 15000 })
  await client.waitForSelector('.call-transcript .line', { timeout: 90000 }).then(() => ok('assistant greeted the caller')).catch(() => fail('assistant did not greet'))
  console.log('      ', (await client.textContent('.call-transcript .line')).slice(0, 140))
  await client.click('button[aria-label="Type instead"]')
  await client.waitForSelector('.call-overlay input', { timeout: 60000 })
  await client.fill('.call-overlay input', 'When is my next hearing?'); await client.keyboard.press('Enter')
  await client.waitForFunction(() => document.querySelectorAll('.call-transcript .line').length >= 3, null, { timeout: 120000 })
    .then(() => ok('assistant answered on the call')).catch(() => fail('no assistant answer on call'))
  const lines = await client.$$eval('.call-transcript .line', (els) => els.map((e) => e.textContent))
  console.log('      ', lines.at(-1).slice(0, 160))
  await client.click('button[aria-label="End call"]')
  await lawyer.goto(`${BASE}/lawyer/calls`); await lawyer.waitForTimeout(1500)
  ;(await lawyer.textContent('.page')).includes('Answered by your assistant') ? ok('lawyer sees assistant-handled call') : fail('call log missing')
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("Available")')
} catch (e) {
  fail(`FATAL ${e.message.split('\n')[0]}`)
} finally {
  await browser.close()
}
console.log(problems.length ? `\n${problems.length} PROBLEM(S)` : '\nALL LIVE CHECKS PASSED')
